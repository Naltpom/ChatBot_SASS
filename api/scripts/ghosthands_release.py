"""Enregistre le dernier build de l'app Ghost Hands publié sur un store (même effet que la carte « Builds publiés » de
l'admin de music), pour le faire depuis le workflow « Build publié Ghost Hands ».

Usage (depuis api/) :
    python -m scripts.ghosthands_release android 29 0.2.0
"""
import argparse
import asyncio

from src.core.database import AsyncSessionLocal
from src.ghosthands.release.router import ReleaseIn, save


async def publish(platform: str, body: ReleaseIn) -> dict:
    async with AsyncSessionLocal() as db:
        return await save(db, platform, body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=["android", "ios"])
    parser.add_argument("build", type=int)
    parser.add_argument("version", nargs="?", default="")
    args = parser.parse_args()
    print(asyncio.run(publish(args.platform, ReleaseIn(build=args.build, version=args.version))))
