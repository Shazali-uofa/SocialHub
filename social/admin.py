from django import forms
from django.utils.html import format_html
from django.contrib import admin
from .node_crypto import encrypt_password
from .models import AuthorProfile, Entry, Follow, Comment, Like, Node, RemoteInboxItem, IMAGE_CONTENT_TYPES
from .content import MAX_IMAGE_BYTES, encode_image, sniff_image_type
from django.contrib.auth.hashers import make_password
from urllib.parse import urlsplit
UPLOADABLE_IMAGES = {
    "image/png": Entry.ContentType.PNG,
    "image/jpeg": Entry.ContentType.JPEG,
}

# For the preview <img> on the change page.
PREVIEW_MIME = {
    Entry.ContentType.PNG: "image/png",
    Entry.ContentType.JPEG: "image/jpeg",
}

class EntryAdminForm(forms.ModelForm):
    """ Admin form for uploading images to node
    images will be stored as base64 in content and will be 
    rendered with the standard set in content_type"""

    image_file = forms.ImageField(
            required=False,
            label="Upload image",
            help_text = "PNG or JPEG, up to 2MBs",)

    class Meta:
        model = Entry
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["content"].required= False
        self.fields["content"].help_text = ("Leave empty for images posts, only plain text and CommonMark")
        if self.instance.pk and self.instance.is_image and not self.is_bound:
            # Avoid printing base64 string
            self.initial["content"] = ""
    
    def clean(self):
        cleaned = super().clean()
        image = cleaned.get("image_file")
        content_type = cleaned.get("content_type")

        # AI Assistance
        # Gemini Bug Fixing 2026-11-11
        # Link to chat: https://gemini.google.com/share/d/1LdeVjpjcTxTilAz3oPhiSlm7Z70L7Vv9?usp=sharing
        if image:
            if image.size > MAX_IMAGE_BYTES:
                self.add_error("image_file", f"Image is larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB.")
            else:
                raw = image.read()
                detected = sniff_image_type(raw)
                if detected is None:
                    self.add_error("image_file", "PNG and JPEG only")
                else:
                    cleaned["content_type"] = detected
                    cleaned["content"] = encode_image(raw)
        elif content_type in IMAGE_CONTENT_TYPES:
            if self.instance.pk and self.instance.content_type == content_type:
                cleaned["content"] = self.instance.content
            else:
                self.add_error("image_file", "Choose an image to upload")
        elif not (cleaned.get("content") or "").strip():
            self.add_error("content", "Content cannot be blank for a text entry")
        return cleaned

@admin.register(Entry)
class EntryAdmin(admin.ModelAdmin):
    form = EntryAdminForm
    list_display = ("title", "author", "content_type", "visibility")
    list_filter = ("visibility", "content_type")
    search_fields = ("title", "author__username", "fqid")
    readonly_fields = ("fqid", "image_preview", "published")
    fieldsets = (
        (None, {"fields": ("author", "title", "description", "visibility", "published")}),
        ("Content", {"fields": ("content_type", "content", "image_file", "image_preview")}),
        ("Technical", {"fields": ("fqid", "github_event_id"), "classes": ("collapse",)}),
    )

    @admin.display(description="Current image")
    def image_preview(self, obj):
        if not obj or not obj.pk or not obj.is_image:
            return "-"
        mime = PREVIEW_MIME.get(obj.content_type)
        if mime is None:
            return "Binary data (no preview)"
        # format_html escapes its arguments, so odd content cannot break out of the attribute.
        return format_html(
            '<img src="data:{};base64,{}" alt="" style="max-width:320px;max-height:320px;">',
            mime,
            obj.content,
        )

# Register SocialHub models in Django Admin
admin.site.register(Follow)
admin.site.register(Comment)
admin.site.register(Like)
admin.site.register(AuthorProfile)




class NodeAdminForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput,
        required=False,
        help_text="Required for new nodes. Leave blank to keep the existing password.",
    )
    outgoing_password = forms.CharField(
    widget=forms.PasswordInput,
    required=False,
    help_text="Password for connecting to the remote node. Leave blank to keep the existing password.",
    )
    class Meta:
        model = Node
        fields = ["url", "username", "is_active","outgoing_username"]

    def clean_url(self):
        url = self.cleaned_data["url"].rstrip("/")
        parsed = urlsplit(url)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise forms.ValidationError(
                "Enter a base HTTPS URL, e.g. https://node.herokuapp.com")

        return url
    # AI Assistance
    # Co-written with Claude (Anthropic, Claude Code) 2026-11-30
    # Prompt: check node-to-node code against phase 3 user stories and fix interop problems
    def clean_username(self):
        #node logins are looked up by username, so two nodes cannot share one
        username = self.cleaned_data["username"]

        if Node.objects.filter(username=username).exclude(
            pk=self.instance.pk
        ).exists():
            raise forms.ValidationError(
                "Another node already uses this username. Give each node its own.")

        return username

    def clean_outgoing_password(self):
        #fail in the form, not with a server error, when the key is unusable
        outgoing_password = self.cleaned_data.get("outgoing_password")

        if outgoing_password:
            try:
                encrypt_password(outgoing_password)
            except ValueError as error:
                raise forms.ValidationError(str(error))

        return outgoing_password

    def clean_password(self):
        password = self.cleaned_data.get("password")

        if not self.instance.pk and not password:
            raise forms.ValidationError("Password is required.")

        return password

    def save(self, commit=True):
        node = super().save(commit=False)

        # Hash the password used by other nodes to authenticate with us.
        password = self.cleaned_data.get("password")
        if password:
            node.password_hash = make_password(password)

        # Encrypt the password we use to authenticate with another node.
        outgoing_password = self.cleaned_data.get("outgoing_password")
        if outgoing_password:
            node.outgoing_password_encrypted = encrypt_password(
                outgoing_password
            )

        if commit:
            node.save()

        return node


@admin.register(Node)
class NodeAdmin(admin.ModelAdmin):
    form = NodeAdminForm
    fields = (
        "url",
        "username",
        "password",
        "is_active",
        "outgoing_username",
        "outgoing_password",
    )
    list_display = ("url", "username", "is_active")
    list_filter = ("is_active",)
    search_fields = ("url", "username")


@admin.register(RemoteInboxItem)
class RemoteInboxItemAdmin(admin.ModelAdmin):
    list_display = (
        "object_type",
        "recipient",
        "author_fqid",
        "received_at",
    )

    list_filter = ("object_type",)
    search_fields = ("object_fqid", "author_fqid")

    readonly_fields = (
        "recipient",
        "sender_node",
        "object_fqid",
        "author_fqid",
        "object_type",
        "payload",
        "received_at",
    )

    def has_add_permission(self, request):
        return False