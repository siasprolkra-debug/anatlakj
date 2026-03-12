import os
from dataclasses import dataclass
from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: set[int]



def load_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Переменная BOT_TOKEN не задана")

    raw_admins = os.getenv("ADMIN_IDS", "")
    admins = {
        int(value.strip())
        for value in raw_admins.split(",")
        if value.strip().isdigit()
    }
    return Settings(bot_token=token, admin_ids=admins)
