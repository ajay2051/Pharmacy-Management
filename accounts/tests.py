"""
Tests for AuthUser, CreateUserView and UserLoginView.

Before running, adjust the two URL constants below to match your accounts/urls.py.
Run with:  python manage.py test accounts

Tests marked [EXPECTED-TO-FAIL?] check behaviour your own swagger docs / constraints imply but
the code I was shown does not obviously guarantee. A failure there is a real finding, not a typo.
"""
import jwt
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from rest_framework.test import APIClient, APITestCase

from accounts.models import AuthUser
from branches.models import Branch

CREATE_USER_URL = "/api/auth/create-user/"  # <-- adjust
LOGIN_URL = "/api/auth/login/"  # <-- adjust

PASSWORD = "MyPassword123!"
HAS_IS_VERIFIED = any(f.name == "is_verified" for f in AuthUser._meta.get_fields())


def make_user(email, role="staff", branch=None, password=PASSWORD, **extra):
    """Create a user without depending on the custom manager's signature."""
    if HAS_IS_VERIFIED:
        extra.setdefault("is_verified", True)
    user = AuthUser(email=email, role=role, branch=branch, **extra)
    user.set_password(password)
    user.save()
    return user


class BaseAccountTestCase(APITestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Downtown", code="DT")
        self.client = APIClient()
        # A client that returns 500 responses instead of re-raising, for "must be a 4xx, not a crash" checks.
        self.lenient_client = APIClient(raise_request_exception=False)

    def payload(self, **overrides):
        data = {
            "first_name": "John",
            "last_name": "Doe",
            "email": "john.doe@example.com",
            "user_number": "+9779852314785",
            "password": PASSWORD,
            "role": "staff",
            "branch": self.branch.pk,
        }
        data.update(overrides)
        return data


# --------------------------------------------------------------------------- model
class AuthUserModelTests(BaseAccountTestCase):
    def test_defaults(self):
        user = make_user("a@example.com", branch=self.branch)
        self.assertEqual(user.role, "staff")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_deleted)
        self.assertEqual(user.extras, {})

    def test_email_is_the_username_field(self):
        self.assertEqual(AuthUser.USERNAME_FIELD, "email")

    def test_password_is_hashed(self):
        user = make_user("a@example.com", branch=self.branch)
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.check_password("wrong"))

    def test_email_must_be_unique(self):
        make_user("dup@example.com", branch=self.branch)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("dup@example.com", branch=self.branch)

    def test_staff_requires_branch(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("nobranch@example.com", role="staff", branch=None)

    def test_branch_admin_requires_branch(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("ba@example.com", role="branch_admin", branch=None)

    def test_super_admin_cannot_have_branch(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("root@example.com", role="super_admin", branch=self.branch)

    def test_valid_role_branch_combinations(self):
        self.assertTrue(make_user("sa@example.com", role="super_admin", branch=None).pk)
        self.assertTrue(make_user("ba@example.com", role="branch_admin", branch=self.branch).pk)
        self.assertTrue(make_user("st@example.com", role="staff", branch=self.branch).pk)

    def test_branch_with_users_cannot_be_deleted(self):
        make_user("a@example.com", branch=self.branch)
        with self.assertRaises(ProtectedError):
            self.branch.delete()

    def test_has_perm_only_for_active_superusers(self):
        root = make_user("root@example.com", role="super_admin", is_superuser=True)
        self.assertTrue(root.has_perm("any.perm"))
        self.assertTrue(root.has_module_perms("any_app"))

        root.is_active = False
        self.assertFalse(root.has_perm("any.perm"))

        regular = make_user("u@example.com", branch=self.branch)
        self.assertFalse(regular.has_perm("any.perm"))
        self.assertFalse(regular.has_module_perms("any_app"))

    def test_has_perm_accepts_obj_argument(self):
        """[EXPECTED-TO-FAIL?] Django calls user.has_perm(perm, obj) - the current signature takes only one arg."""
        root = make_user("root@example.com", role="super_admin", is_superuser=True)
        self.assertTrue(root.has_perm("any.perm", None))


# --------------------------------------------------------------------------- create user
class CreateUserViewTests(BaseAccountTestCase):
    def test_creates_user_with_valid_data(self):
        r = self.client.post(CREATE_USER_URL, self.payload(), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("message", r.data)
        self.assertEqual(r.data["data"]["email"], "john.doe@example.com")
        user = AuthUser.objects.get(email="john.doe@example.com")
        self.assertEqual(user.role, "staff")
        self.assertEqual(user.branch, self.branch)

    def test_endpoint_is_public(self):
        """AllowAny: no token required."""
        self.assertEqual(self.client.post(CREATE_USER_URL, self.payload(), format="json").status_code, 201)

    def test_password_is_hashed_and_never_returned(self):
        r = self.client.post(CREATE_USER_URL, self.payload(), format="json")
        self.assertNotIn("password", r.data["data"])
        user = AuthUser.objects.get(email="john.doe@example.com")
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))

    def test_required_fields(self):
        for field in ("email", "password"):
            data = self.payload()
            data.pop(field)
            r = self.client.post(CREATE_USER_URL, data, format="json")
            self.assertEqual(r.status_code, 400, field)
        self.assertEqual(AuthUser.objects.count(), 0)

    def test_invalid_email_rejected(self):
        for bad in ("not-an-email", "a@", "@example.com", ""):
            r = self.client.post(CREATE_USER_URL, self.payload(email=bad), format="json")
            self.assertEqual(r.status_code, 400, bad)

    def test_duplicate_email_rejected(self):
        self.client.post(CREATE_USER_URL, self.payload(), format="json")
        r = self.client.post(CREATE_USER_URL, self.payload(), format="json")
        self.assertIn(r.status_code, (400, 409))  # your swagger documents 409; DRF's UniqueValidator gives 400
        self.assertEqual(AuthUser.objects.filter(email="john.doe@example.com").count(), 1)

    def test_password_rules(self):
        """Docs: 8-16 chars, at least one uppercase letter and one special character."""
        weak = {
            "too short": "Ab1!",
            "too long": "Abcdefghij1!klmnopq",
            "no uppercase": "mypassword123!",
            "no special character": "MyPassword123",
        }
        for label, pw in weak.items():
            r = self.client.post(CREATE_USER_URL, self.payload(email=f"{label.replace(' ', '')}@example.com", password=pw), format="json")
            self.assertEqual(r.status_code, 400, label)

    def test_name_rules(self):
        """Docs: max 20 characters, letters and spaces only."""
        for field in ("first_name", "last_name"):
            for bad in ("John3", "John_Doe", "J" * 21):
                r = self.client.post(CREATE_USER_URL, self.payload(**{field: bad}), format="json")
                self.assertEqual(r.status_code, 400, f"{field}={bad}")

    def test_non_super_admin_without_branch_is_a_400_not_a_crash(self):
        """[EXPECTED-TO-FAIL?] The DB constraint requires a branch; the API should validate it first (otherwise a 500)."""
        data = self.payload()
        data.pop("branch")
        r = self.lenient_client.post(CREATE_USER_URL, data, format="json")
        self.assertEqual(r.status_code, 400)

    def test_unknown_branch_rejected(self):
        r = self.lenient_client.post(CREATE_USER_URL, self.payload(branch=99999), format="json")
        self.assertEqual(r.status_code, 400)

    def test_anonymous_cannot_self_assign_super_admin(self):
        """
        [EXPECTED-TO-FAIL?] Your swagger lists role / is_superuser / is_staff as writable on a PUBLIC endpoint.
        Whatever the response code, no privileged account may come out of an anonymous request.
        """
        data = self.payload(email="evil@example.com", role="super_admin", is_superuser=True, is_staff=True, branch=None)
        self.lenient_client.post(CREATE_USER_URL, data, format="json")
        self.assertFalse(AuthUser.objects.filter(email="evil@example.com", is_superuser=True).exists())
        self.assertFalse(AuthUser.objects.filter(email="evil@example.com", is_staff=True).exists())
        self.assertFalse(AuthUser.objects.filter(email="evil@example.com", role="super_admin").exists())

    def test_anonymous_cannot_self_assign_branch_admin(self):
        """[EXPECTED-TO-FAIL?] Same concern for the Branch Admin role."""
        self.lenient_client.post(CREATE_USER_URL, self.payload(email="ba@example.com", role="branch_admin"), format="json")
        self.assertFalse(AuthUser.objects.filter(email="ba@example.com", role="branch_admin").exists())

    def test_response_never_leaks_password_even_on_error(self):
        r = self.client.post(CREATE_USER_URL, self.payload(email="bad"), format="json")
        self.assertNotIn(PASSWORD, str(r.data))

    def test_wrong_method_not_allowed(self):
        self.assertEqual(self.client.get(CREATE_USER_URL).status_code, 405)


# --------------------------------------------------------------------------- login
class UserLoginViewTests(BaseAccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("login@example.com", role="branch_admin", branch=self.branch, first_name="Ajay", last_name="Thakur", user_number="9800000000")

    def login(self, email="login@example.com", password=PASSWORD):
        return self.client.post(LOGIN_URL, {"email": email, "password": password}, format="json")

    def test_successful_login_returns_tokens_and_profile(self):
        r = self.login()
        self.assertEqual(r.status_code, 200, r.data)
        for key in ("message", "access", "refresh", "user"):
            self.assertIn(key, r.data)
        self.assertEqual(r.data["user"]["email"], "login@example.com")
        self.assertEqual(r.data["user"]["role"], "branch_admin")
        self.assertEqual(r.data["user"]["user_id"], self.user.pk)
        self.assertIn("timezone", r.data["user"])

    def test_access_token_claims(self):
        token = self.login().data["access"]
        claims = jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])
        self.assertEqual(claims["email"], "login@example.com")
        self.assertEqual(claims["role"], "branch_admin")
        self.assertEqual(claims["user_id"], self.user.pk)
        self.assertNotIn("password", claims)

    def test_access_and_refresh_tokens_differ(self):
        r = self.login()
        self.assertNotEqual(r.data["access"], r.data["refresh"])

    def test_wrong_password_rejected(self):
        r = self.login(password="Wrong-Pass-1!")
        self.assertIn(r.status_code, (400, 401))
        self.assertNotIn("access", r.data)

    def test_unknown_email_rejected_with_same_status_as_wrong_password(self):
        """No user enumeration: unknown email and wrong password must look identical."""
        unknown = self.login(email="nobody@example.com")
        wrong = self.login(password="Wrong-Pass-1!")
        self.assertIn(unknown.status_code, (400, 401))
        self.assertEqual(unknown.status_code, wrong.status_code)

    def test_missing_fields_rejected(self):
        self.assertEqual(self.client.post(LOGIN_URL, {"email": "login@example.com"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(LOGIN_URL, {"password": PASSWORD}, format="json").status_code, 400)
        self.assertEqual(self.client.post(LOGIN_URL, {}, format="json").status_code, 400)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        r = self.login()
        self.assertIn(r.status_code, (400, 401))
        self.assertNotIn("access", r.data)

    def test_soft_deleted_user_cannot_login(self):
        """[EXPECTED-TO-FAIL?] BaseModel has is_deleted; a soft-deleted account should not authenticate."""
        self.user.is_deleted = True
        self.user.save()
        r = self.lenient_client.post(LOGIN_URL, {"email": "login@example.com", "password": PASSWORD}, format="json")
        self.assertIn(r.status_code, (400, 401))

    def test_unverified_user_cannot_login(self):
        if not HAS_IS_VERIFIED:
            self.skipTest("AuthUser has no is_verified field in the model shown; the view reads user.is_verified.")
        self.user.is_verified = False
        self.user.save()
        r = self.login()
        self.assertEqual(r.status_code, 400)
        self.assertIn("not verified", str(r.data).lower())

    def test_view_works_with_the_model_as_defined(self):
        """
        [EXPECTED-TO-FAIL?] The view does `user.is_verified`, but the AuthUser model you shared has no such field.
        If this fails with AttributeError / 500, add the field (or remove the check).
        """
        self.assertTrue(HAS_IS_VERIFIED, "AuthUser has no is_verified field")

    def test_login_is_public_and_post_only(self):
        self.assertEqual(self.client.get(LOGIN_URL).status_code, 405)
        self.assertEqual(self.login().status_code, 200)  # no Authorization header needed

    def test_password_never_in_response(self):
        r = self.login()
        self.assertNotIn(PASSWORD, str(r.data))
        self.assertNotIn("password", r.data["user"])

    def test_last_login_field_is_present(self):
        self.assertIn("last_login", self.login().data["user"])