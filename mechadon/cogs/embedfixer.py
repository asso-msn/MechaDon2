from collections import deque
from urllib.parse import urlparse

from discord import Embed, Message, RawMessageUpdateEvent
from discord.ext.commands import Cog

from mechadon.cogs import BaseCog

TWITTER_HOSTS = {
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}
FIXED_HOST = "fixupx.com"


def is_twitter_url(url: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme in ("http", "https")
        and parsed.netloc.lower() in TWITTER_HOSTS
        and "/status/" in parsed.path
    )


def get_twitter_urls(content: str) -> list[str]:
    return [word for word in content.split() if is_twitter_url(word)]


def to_fixed_url(url: str) -> str:
    return urlparse(url)._replace(netloc=FIXED_HOST).geturl()


def has_twitter_video(embeds: list[Embed]) -> bool:
    return any(
        embed.video and embed.url and is_twitter_url(embed.url)
        for embed in embeds
    )


class EmbedfixerCog(BaseCog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The embed can be present on creation or arrive in a later update,
        # and both events can race before the suppression lands
        self.handled_message_ids = deque(maxlen=100)

    @Cog.listener()
    async def on_message(self, message: Message):
        await self.fix_embeds(message)

    @Cog.listener()
    async def on_raw_message_edit(self, payload: RawMessageUpdateEvent):
        embeds = [Embed.from_dict(x) for x in payload.data.get("embeds", [])]
        if not has_twitter_video(embeds):
            return
        channel = self.bot.get_channel(payload.channel_id)
        if not channel:
            return
        message = await channel.fetch_message(payload.message_id)
        await self.fix_embeds(message)

    async def fix_embeds(self, message: Message):
        if not message.guild or message.author == self.bot.user:
            return
        if message.id in self.handled_message_ids:
            return
        if message.flags.suppress_embeds:
            return
        urls = get_twitter_urls(message.content)
        if not urls or not has_twitter_video(message.embeds):
            return
        permissions = message.channel.permissions_for(message.guild.me)
        if not permissions.manage_messages or not permissions.send_messages:
            return

        self.handled_message_ids.append(message.id)
        await message.edit(suppress=True)
        await message.reply(
            "\n".join(map(to_fixed_url, urls)), mention_author=False
        )
