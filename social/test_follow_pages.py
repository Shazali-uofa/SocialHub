from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from . import follow_logic as fl
from .viewer_context import user_fqid


class FollowPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user(username="alice", password="x")
        self.b = User.objects.create_user(username="bob", password="x")
        self.c = User.objects.create_user(username="carol", password="x")
        self.A, self.B, self.C = user_fqid(self.a), user_fqid(self.b), user_fqid(self.c)

    def test_page_requires_login(self):
        r = self.client.get(reverse("friends:list"))
        self.assertEqual(r.status_code, 302)

    def test_follow_needs_post(self):
        self.client.force_login(self.a)
        r = self.client.get(reverse("friends:follow", args=[self.b.pk]))
        self.assertEqual(r.status_code, 405)

    def test_follow_creates_pending_request(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("friends:follow", args=[self.b.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(fl.follow_state(self.A, self.B), "requesting")

    def test_cannot_follow_self(self):
        self.client.force_login(self.a)
        self.client.post(reverse("friends:follow", args=[self.a.pk]))
        self.assertEqual(fl.follow_state(self.A, self.A), "none")

    def test_unknown_author_is_404(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse("friends:follow", args=["9999"])).status_code, 404)
        self.assertEqual(self.client.post(reverse("friends:follow", args=["abc"])).status_code, 404)

    def test_approve(self):
        fl.request_follow(self.A, self.B)
        self.client.force_login(self.b)
        self.client.post(reverse("friends:approve", args=[self.a.pk]))
        self.assertEqual(fl.follow_state(self.A, self.B), "accepted")

    def test_only_the_followed_user_can_approve(self):
        fl.request_follow(self.A, self.B)
        self.client.force_login(self.c)   #carol tries to approve alice's request to bob
        self.client.post(reverse("friends:approve", args=[self.a.pk]))
        self.assertEqual(fl.follow_state(self.A, self.B), "requesting")

    def test_deny(self):
        fl.request_follow(self.A, self.B)
        self.client.force_login(self.b)
        self.client.post(reverse("friends:deny", args=[self.a.pk]))
        self.assertEqual(fl.follow_state(self.A, self.B), "rejected")

    def test_unfollow(self):
        fl.request_follow(self.A, self.B)
        fl.accept(self.A, self.B)
        self.client.force_login(self.a)
        self.client.post(reverse("friends:unfollow", args=[self.b.pk]))
        self.assertEqual(fl.follow_state(self.A, self.B), "none")

    def test_page_lists_followers_and_marks_friends(self):
        for x, y in ((self.A, self.B), (self.B, self.A), (self.C, self.B)):
            fl.request_follow(x, y)
            fl.accept(x, y)
        self.client.force_login(self.b)
        r = self.client.get(reverse("friends:list"))
        self.assertEqual(r.status_code, 200)
        followers = {p["name"]: p["is_friend"] for p in r.context["followers"]}
        self.assertEqual(followers, {"alice": True, "carol": False})
        self.assertEqual(r.context["friend_count"], 1)

    def test_page_shows_pending_requests(self):
        fl.request_follow(self.A, self.B)
        self.client.force_login(self.b)
        r = self.client.get(reverse("friends:list"))
        self.assertEqual([p["name"] for p in r.context["requests"]], ["alice"])