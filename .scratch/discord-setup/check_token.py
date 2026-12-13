import sys, json
sys.path.insert(0, "/Users/skyyu6407/.hermes/hermes-agent")
from plugins.platforms.discord.onboarding import check_bot_token

token = sys.stdin.read().strip()
try:
    result = check_bot_token(token)
except Exception as e:
    print(json.dumps({"ok": False, "error": str(e), "type": type(e).__name__}))
    sys.exit(1)

print(json.dumps({
    "ok": True,
    "app_id": result.app_id,
    "bot_name": result.bot_name,
    "owners": [{"id": uid, "name": name} for uid, name in result.owners],
    "message_content_intent": result.message_content,
    "server_members_intent": result.server_members,
    "server_count": result.server_count,
    "invite_url": result.invite_url,
    "bot_settings_url": result.bot_settings_url,
}))