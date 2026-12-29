from urllib.parse import quote

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from . import follow_logic as fl
from .viewer_context import user_fqid


def enc(fqid):
    #percent-encode an fqid the way it appears in the url
    return quote(fqid, safe="")


class FollowApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user(username="a", password="x")
        self.b = User.objects.create_user(username="b", password="x")
        self.c = User.objects.create_user(username="c", password="x")
        self.A, self.B, self.C = user_fqid(self.a), user_fqid(self.b), user_fqid(self.c)

    def as_user(self, user):
        self.client.force_authenticate(user=user)

    def follow(self, actor, target_fqid):
        #helper: actor sends a follow request
        self.as_user(actor)
        return self.client.put(f"/api/authors/{actor.pk}/following/{enc(target_fqid)}")

    def approve(self, owner, follower_fqid):
        #helper: owner approves a follower
        self.as_user(owner)
        return self.client.put(f"/api/authors/{owner.pk}/followers/{enc(follower_fqid)}")

    def test_follow_request_created(self):
        r = self.follow(self.a, self.B)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["type"], "follow")
        self.assertEqual(r.data["actor"]["id"], self.A)
        self.assertEqual(r.data["actor"]["displayName"], "a")   #real author data
        self.assertEqual(r.data["object"]["id"], self.B)

    def test_follow_twice_is_not_created_again(self):
        self.follow(self.a, self.B)
        r = self.follow(self.a, self.B)
        self.assertEqual(r.status_code, 200)

    def test_cannot_follow_self(self):
        r = self.follow(self.a, self.A)
        self.assertEqual(r.status_code, 400)

    def test_pending_request_is_not_following_yet(self):
        self.follow(self.a, self.B)
        r = self.client.get(f"/api/authors/{self.a.pk}/following/{enc(self.B)}")
        self.assertEqual(r.status_code, 404)

    def test_follow_requests_list(self):
        self.follow(self.a, self.B)
        self.follow(self.c, self.B)
        self.as_user(self.b)
        r = self.client.get(f"/api/authors/{self.b.pk}/follow_requests")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["items"]), 2)

    def test_approve_makes_follower_and_following(self):
        self.follow(self.a, self.B)
        r = self.approve(self.b, self.A)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["id"], self.A)
        #bbb's followers list now has a
        r = self.client.get(f"/api/authors/{self.b.pk}/followers")
        self.assertEqual([x["id"] for x in r.data["followers"]], [self.A])
        #single-follower check
        r = self.client.get(f"/api/authors/{self.b.pk}/followers/{enc(self.A)}")
        self.assertEqual(r.status_code, 200)
        #a's following list now has b
        self.as_user(self.a)
        r = self.client.get(f"/api/authors/{self.a.pk}/following")
        self.assertEqual([x["id"] for x in r.data["following"]], [self.B])
        r = self.client.get(f"/api/authors/{self.a.pk}/following/{enc(self.B)}")
        self.assertEqual(r.status_code, 200)

    def test_approve_without_request_is_404(self):
        r = self.approve(self.b, self.A)
        self.assertEqual(r.status_code, 404)

    def test_approved_request_leaves_pending_list(self):
        self.follow(self.a, self.B)
        self.approve(self.b, self.A)
        r = self.client.get(f"/api/authors/{self.b.pk}/follow_requests")
        self.assertEqual(len(r.data["items"]), 0)

    def test_deny_pending_request(self):
        self.follow(self.c, self.B)
        self.as_user(self.b)
        r = self.client.delete(f"/api/authors/{self.b.pk}/followers/{enc(self.C)}")
        self.assertEqual(r.status_code, 204)
        r = self.client.get(f"/api/authors/{self.b.pk}/follow_requests")
        self.assertEqual(len(r.data["items"]), 0)
        r = self.client.get(f"/api/authors/{self.b.pk}/followers/{enc(self.C)}")
        self.assertEqual(r.status_code, 404)

    def test_deny_nothing_is_404(self):
        self.as_user(self.b)
        r = self.client.delete(f"/api/authors/{self.b.pk}/followers/{enc(self.C)}")
        self.assertEqual(r.status_code, 404)

    def test_unfollow(self):
        self.follow(self.a, self.B)
        self.approve(self.b, self.A)
        self.as_user(self.a)
        r = self.client.delete(f"/api/authors/{self.a.pk}/following/{enc(self.B)}")
        self.assertEqual(r.status_code, 204)
        self.as_user(self.b)
        r = self.client.get(f"/api/authors/{self.b.pk}/followers/{enc(self.A)}")
        self.assertEqual(r.status_code, 404)
        #unfollowing again finds nothing
        self.as_user(self.a)
        r = self.client.delete(f"/api/authors/{self.a.pk}/following/{enc(self.B)}")
        self.assertEqual(r.status_code, 404)

    def test_remove_existing_follower(self):
        self.follow(self.a, self.B)
        self.approve(self.b, self.A)
        r = self.client.delete(f"/api/authors/{self.b.pk}/followers/{enc(self.A)}")
        self.assertEqual(r.status_code, 204)
        self.as_user(self.a)
        r = self.client.get(f"/api/authors/{self.a.pk}/following/{enc(self.B)}")
        self.assertEqual(r.status_code, 404)

    #permission checks

    def test_anonymous_is_rejected(self):
        self.client.force_authenticate(user=None)
        r = self.client.get(f"/api/authors/{self.b.pk}/follow_requests")
        self.assertIn(r.status_code, (401, 403))

    def test_cannot_read_someone_elses_follow_requests(self):
        self.as_user(self.a)
        r = self.client.get(f"/api/authors/{self.b.pk}/follow_requests")
        self.assertEqual(r.status_code, 403)

    def test_cannot_approve_for_someone_else(self):
        self.follow(self.c, self.B)
        self.as_user(self.a)   #a is not b
        r = self.client.put(f"/api/authors/{self.b.pk}/followers/{enc(self.C)}")
        self.assertEqual(r.status_code, 403)
        #the request is still pending
        self.assertEqual(fl.get_follow_requests(self.B).count(), 1)

    def test_cannot_follow_on_behalf_of_someone_else(self):
        self.as_user(self.a)
        r = self.client.put(f"/api/authors/{self.b.pk}/following/{enc(self.C)}")
        self.assertEqual(r.status_code, 403)

    def test_any_logged_in_user_can_read_followers(self):
        self.as_user(self.c)
        r = self.client.get(f"/api/authors/{self.b.pk}/followers")
        self.assertEqual(r.status_code, 200)