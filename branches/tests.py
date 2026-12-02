from utils.testing import BaseAPITestCase


class BranchAccessTests(BaseAPITestCase):
    def test_super_admin_manages_all_branches(self):
        c = self.as_user(self.super_admin)
        self.assertEqual(c.get("/api/branches/").data["count"], 2)
        r = c.post("/api/branches/", {"name": "Eastside", "code": "es"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["code"], "ES")  # normalised
        pk = r.data["id"]
        self.assertEqual(c.patch(f"/api/branches/{pk}/", {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(c.delete(f"/api/branches/{pk}/").status_code, 204)

    def test_duplicate_code_rejected(self):
        r = self.as_user(self.super_admin).post("/api/branches/", {"name": "Other", "code": "DT"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_branch_admin_and_staff_cannot_write(self):
        for user in (self.admin_a, self.staff_a):
            c = self.as_user(user)
            self.assertEqual(c.post("/api/branches/", {"name": "X", "code": "X"}, format="json").status_code, 403)
            self.assertEqual(c.patch(f"/api/branches/{self.branch_a.pk}/", {"name": "Y"}, format="json").status_code, 403)
            self.assertEqual(c.delete(f"/api/branches/{self.branch_a.pk}/").status_code, 403)

    def test_non_super_users_only_see_their_own_branch(self):
        c = self.as_user(self.staff_a)
        results = c.get("/api/branches/").data["results"]
        self.assertEqual([b["id"] for b in results], [self.branch_a.pk])
        self.assertEqual(c.get(f"/api/branches/{self.branch_b.pk}/").status_code, 404)

    def test_branch_with_users_cannot_be_deleted(self):
        r = self.as_user(self.super_admin).delete(f"/api/branches/{self.branch_a.pk}/")
        self.assertEqual(r.status_code, 409)