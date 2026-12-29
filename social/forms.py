
import base64

from django import forms
from .models import Entry, AuthorProfile, EDITABLE_VISIBILITIES



# Form for creating and editing posts
class EntryForm(forms.ModelForm):
    image_file = forms.ImageField(
        required=False,
        label="Upload Image (optional)",
        help_text="Upload a PNG or JPEG image.",
    )

    class Meta:
        model = Entry
        fields = [
            "title",
            "description",
            "content_type",
            "content",
            "visibility",
        ]

        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Title"}
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 2,
                    "placeholder": "Brief description...",
                }
            ),
            "content_type": forms.Select(
                attrs={"class": "form-select"}
            ),
            "content": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 8,
                    "placeholder": "Write your post...",
                }
            ),
            "visibility": forms.Select(
                attrs={"class": "form-select"}
            ),
        }

    def __init__(self, *args, **kwargs):
        entry_instance = kwargs.pop("entry", None)

        if entry_instance and "instance" not in kwargs:
            kwargs["instance"] = entry_instance

        super().__init__(*args, **kwargs)

        self.fields["content_type"].required = False
        self.fields["visibility"].required = False
        self.fields["content"].required = False

        self.fields["content_type"].initial = Entry.ContentType.PLAIN
        self.fields["visibility"].initial = Entry.Visibility.PUBLIC
        self.fields["visibility"].choices = EDITABLE_VISIBILITIES

        # Don't display stored Base64 image data in the editor.
        if self.instance.pk and self.instance.is_image and not self.is_bound:
            self.initial["content"] = ""

    def clean(self):
        cleaned_data = super().clean()

        content_type = cleaned_data.get("content_type")
        image_file = cleaned_data.get("image_file")
        content = cleaned_data.get("content") or ""

        # New image uploaded: replace the old content.
        if image_file:
            mime_type = image_file.content_type

            if mime_type == "image/png":
                cleaned_data["content_type"] = Entry.ContentType.PNG
            elif mime_type in ("image/jpeg", "image/jpg"):
                cleaned_data["content_type"] = Entry.ContentType.JPEG
            else:
                self.add_error(
                    "image_file",
                    "Only PNG and JPEG images are supported.",
                )
                return cleaned_data

            cleaned_data["content"] = base64.b64encode(
                image_file.read()
            ).decode("utf-8")

        elif content_type in (
            Entry.ContentType.PNG,
            Entry.ContentType.JPEG,
            Entry.ContentType.BASE64,
        ):
            # Editing an existing image without uploading a new one:
            # preserve the original image data.
            if (
                self.instance.pk
                and self.instance.is_image
                and self.instance.content_type == content_type
            ):
                cleaned_data["content"] = self.instance.content
            else:
                self.add_error(
                    "image_file",
                    "Please upload an image.",
                )

        else:
            # Text and Markdown posts require actual content.
            if not content.strip():
                self.add_error(
                    "content",
                    "Content cannot be blank for text posts.",
                )

        return cleaned_data

    def save(self, author=None, commit=True):
        entry = super().save(commit=False)

        if author:
            entry.author = author

        if commit:
            entry.save()

        return entry


# Form for editing a user's profile
class AuthorProfileForm(forms.ModelForm):

    class Meta:
        model = AuthorProfile

        fields = [
            "display_name",
            "description",
            "profile_image",
            "github",
        ]

        labels = {
            "display_name": "Display Name",
            "description": "Bio / Description",
            "profile_image": "Profile Picture URL",
            "github": "GitHub Profile URL",
        }

        widgets = {
            "display_name": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "description": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "profile_image": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "https://example.com/avatar.jpg",
                }
            ),
            "github": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "https://github.com/username",
                }
            ),
        }
