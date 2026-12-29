import json
import urllib.parse
import urllib.request
import urllib.error
from django.utils.dateparse import parse_datetime
from .models import Entry
from .node_sender import deliver_entry_to_remote_inboxes


def extract_github_username(github_url_or_handle: str) -> str:
    """Extracts 'octocat' from 'https://github.com/octocat' or raw 'octocat'."""
    if not github_url_or_handle:
        return ""
    val = github_url_or_handle.strip().rstrip("/")
    if val.startswith(("http://", "https://")):
        path = urllib.parse.urlparse(val).path.strip("/")
        return path.split("/")[0] if path else ""
    return val


def sync_github_activity(user) -> int:
    """
    Fetches recent public events from GitHub and saves new events as public entries.
    Returns the number of new entries created.
    """
    if not hasattr(user, "profile") or not user.profile.github:
        return 0

    username = extract_github_username(user.profile.github)
    if not username:
        return 0

    api_url = f"https://api.github.com/users/{username}/events/public"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "cmput404-group-16-app",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status != 200:
                return 0
            raw_data = response.read().decode("utf-8")
            events = json.loads(raw_data)
    except Exception:
        # Gracefully handle network errors, timeouts, or GitHub rate limits
        return 0

    if not isinstance(events, list):
        return 0

    created_count = 0
    # Process up to 10 most recent events to prevent hitting rate limits
    for event in events[:10]:
        if not isinstance(event, dict):
            continue

        event_id = str(event.get("id", ""))
        if not event_id:
            continue

        # Prevent duplicate entries
        if Entry.objects.filter(github_event_id=event_id).exists():
            continue

        event_type = event.get("type", "Activity")
        repo_name = event.get("repo", {}).get("name", "GitHub")
        created_at_str = event.get("created_at")
        published_dt = parse_datetime(created_at_str) if created_at_str else None

        title = f"GitHub {event_type} on {repo_name}"

        # Format commit or event payload
        payload = event.get("payload", {})
        commits = payload.get("commits") or []
        ref = payload.get("ref", "")
        branch = ref.replace("refs/heads/", "") if ref else ""
        head_full = str(payload.get("head", ""))
        head = head_full[:7]

        commit_msg = ""
        # If GitHub event payload did not include commits list, attempt to fetch the head commit message
        if not commits and head_full and repo_name and event_type == "PushEvent":
            commit_api = f"https://api.github.com/repos/{repo_name}/commits/{head_full}"
            try:
                c_req = urllib.request.Request(
                    commit_api,
                    headers={
                        "Accept": "application/vnd.github.v3+json",
                        "User-Agent": "cmput404-group-16-app",
                    },
                )
                with urllib.request.urlopen(c_req, timeout=3) as c_res:
                    if c_res.status == 200:
                        c_data = json.loads(c_res.read().decode("utf-8"))
                        commit_msg = c_data.get("commit", {}).get("message", "").strip()
            except Exception:
                commit_msg = ""

        if commits:
            commit_lines = [f"- {c.get('message', '').strip()}" for c in commits if c.get("message")]
            branch_info = f" ({branch})" if branch else ""
            content = f"Pushed to {repo_name}{branch_info}:\n" + "\n".join(commit_lines)
        elif commit_msg:
            branch_info = f" ({branch})" if branch else ""
            content = f"Pushed commit {head} to {repo_name}{branch_info}:\n\n{commit_msg}"
        elif branch and head:
            commit_link = f"https://github.com/{repo_name}/commit/{head_full}" if head_full else ""
            content = f"Pushed new updates to branch '{branch}' in {repo_name} (commit {head}).\n{commit_link}".strip()
        elif branch:
            content = f"Pushed new updates to branch '{branch}' in {repo_name}."
        else:
            content = f"GitHub {event_type} on repository {repo_name}."

        entry = Entry(
            author=user,
            title=title,
            description=f"Automated GitHub activity for {username}",
            content=content,
            visibility=Entry.Visibility.PUBLIC,
            github_event_id=event_id,
        )
        if published_dt:
            entry.published = published_dt
        entry.save()
        deliver_entry_to_remote_inboxes(entry)
        created_count += 1

    return created_count
