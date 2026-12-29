from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from . import follow_logic as fl
from .viewer_context import build_viewer_context, user_fqid


class ViewerContextTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user(username="a", password="x")
        self.b = User.objects.create_user(username="b", password="x")
        self.c = User.objects.create_user(username="c", password="x")

    def follow(self, who, target, accept=True):
        fl.request_follow(user_fqid(who), user_fqid(target))
        if accept:
            fl.accept(user_fqid(who), user_fqid(target))

    def test_anonymous_viewer_has_no_relations(self):
        ctx = build_viewer_context(AnonymousUser())
        self.assertIsNone(ctx.author_id)
        self.assertEqual(ctx.following_ids, frozenset())
        self.assertEqual(ctx.follower_ids, frozenset())

    def test_pending_follow_does_not_count(self):
        self.follow(self.a, self.b, accept=False)
        ctx = build_viewer_context(self.a)
        self.assertEqual(ctx.following_ids, frozenset())

    def test_accepted_follow_is_following_but_not_friend(self):
        self.follow(self.a, self.b)
        ctx = build_viewer_context(self.a)
        self.assertEqual(ctx.author_id, self.a.pk)
        self.assertEqual(ctx.following_ids, frozenset({self.b.pk}))
        self.assertEqual(ctx.follower_ids, frozenset())
        self.assertTrue(ctx.follows(self.b.pk))
        self.assertFalse(ctx.is_friend(self.b.pk))

    def test_mutual_accepted_follow_is_friend(self):
        self.follow(self.a, self.b)
        self.follow(self.b, self.a)
        ctx = build_viewer_context(self.a)
        self.assertTrue(ctx.is_friend(self.b.pk))
        self.assertFalse(ctx.is_friend(self.c.pk))

    def test_unfollow_ends_friendship(self):
        self.follow(self.a, self.b)
        self.follow(self.b, self.a)
        fl.unfollow(user_fqid(self.a), user_fqid(self.b))
        ctx = build_viewer_context(self.b)
        self.assertFalse(ctx.is_friend(self.a.pk))

    def test_remote_author_is_ignored(self):
        remote = "http://other-node/api/authors/9"
        fl.request_follow(user_fqid(self.a), remote)
        fl.accept(user_fqid(self.a), remote)
        ctx = build_viewer_context(self.a)
        self.assertEqual(ctx.following_ids, frozenset())