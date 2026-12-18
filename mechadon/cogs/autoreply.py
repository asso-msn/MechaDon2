import random
import re
from io import BytesIO

import requests
import sqlalchemy as sa
from discord import File, Message
from discord.ext.commands import Cog, Context, command, has_permissions
from discord.ext.commands.errors import CommandError, MissingPermissions

from mechadon import db
from mechadon.cogs import BaseCog


class Autoreply(db.Base):
    __tablename__ = "autoreplies"

    trigger = sa.Column(sa.String, nullable=False, primary_key=True)
    partial = sa.Column(sa.Boolean, default=False)
    added_by = sa.Column(db.Id)
    server_id = sa.Column(db.Id, nullable=False, primary_key=True)
    text = sa.Column(sa.String)
    random = sa.Column(sa.Integer)

    def matches(self, s: str):
        return trigger_matches(self.trigger, s, self.partial)


class ReplyAlias(db.Base):
    alias = sa.Column(sa.String, nullable=False, primary_key=True)
    server_id = sa.Column(db.Id, nullable=False, primary_key=True)
    trigger = sa.Column(sa.String, nullable=False)
    added_by = sa.Column(db.Id)

    def matches(self, s: str):
        return trigger_matches(self.alias, s)

    def __str__(self):
        return f"{self.alias} -> {self.trigger}"


def trigger_matches(trigger: str, s: str, partial: bool = False):
    s = s.lower()
    if trigger.startswith("`/") and trigger.endswith("/`"):
        return re.match(trigger[2:-2], s)
    trigger = trigger.lower()
    if not partial:
        return trigger == s
    return trigger in s.split()


QUOTE_PAIRS = [('"', '"'), ("“", "”")]


def unquote(s: str):
    for start, end in QUOTE_PAIRS:
        if len(s) >= 2 and s.startswith(start) and s.endswith(end):
            return s[1:-1]
    return s


class AutoreplyCog(BaseCog):
    @staticmethod
    def get_autoreplies(guild):
        return db.session.query(Autoreply).filter_by(server_id=guild.id)

    @staticmethod
    def get_reply_aliases(guild):
        return db.session.query(ReplyAlias).filter_by(server_id=guild.id)

    def resolve_reply(self, guild, name: str):
        name = name.lower()
        reply_db = (
            self.get_autoreplies(guild)
            .filter(sa.func.lower(Autoreply.trigger) == name)
            .first()
        )
        if reply_db:
            return reply_db
        alias_db = (
            self.get_reply_aliases(guild)
            .filter(sa.func.lower(ReplyAlias.alias) == name)
            .first()
        )
        if not alias_db:
            return None
        return (
            self.get_autoreplies(guild)
            .filter_by(trigger=alias_db.trigger)
            .first()
        )

    def get_matching_replies(self, message: Message):
        replies = {x.trigger: x for x in self.get_autoreplies(message.guild)}
        matching = {
            trigger
            for trigger, reply in replies.items()
            if reply.matches(message.content)
        }
        matching.update(
            alias.trigger
            for alias in self.get_reply_aliases(message.guild)
            if alias.trigger in replies and alias.matches(message.content)
        )
        return [replies[x] for x in replies if x in matching]

    @Cog.listener()
    async def on_message(self, message: Message):
        if message.author.bot:
            return
        for reply in self.get_matching_replies(message):
            if reply.random:
                if random.randint(1, reply.random) != 1:
                    continue
            with message.channel.typing():
                await message.reply(reply.text)

    @command("reply")
    @has_permissions(administrator=True)
    async def add_reply(self, context: Context, name, *, text=None):
        text = text or ""
        files = context.message.embeds + context.message.attachments
        if files:
            urls = " ".join(x.url for x in files)
            if text:
                text += "\n" + urls
            else:
                text = urls
        if not text:
            autoreply_db = (
                self.get_autoreplies(context.guild)
                .filter_by(trigger=name)
                .first()
            )
            if not autoreply_db:
                return await self.reply(context, "No such reply to delete")
            db.session.delete(autoreply_db)
            self.get_reply_aliases(context.guild).filter_by(
                trigger=autoreply_db.trigger
            ).delete()
            db.session.commit()
            return await self.reply(context, "Deleted reply", name)

        db.update_or_create(
            Autoreply,
            trigger=name,
            server_id=context.guild.id,
            text=text,
            added_by=context.author.id,
            filter_keys=["trigger", "server_id"],
        )
        db.session.commit()
        await self.reply(context, "Reply", name, "added")

    @command()
    async def replies(self, context: Context):
        triggers = [x.trigger for x in self.get_autoreplies(context.guild)]
        await self.reply(context, *triggers, sep="\n")

    @command()
    async def replyalias(self, context: Context, alias=None, *, trigger=None):
        if alias is None:
            aliases = self.get_reply_aliases(context.guild)
            return await self.reply_list(context, aliases)
        if not context.author.guild_permissions.administrator:
            raise MissingPermissions(["administrator"])
        alias_db = self.get_reply_aliases(context.guild).filter_by(
            alias=alias
        ).first()
        if trigger is None:
            if not alias_db:
                raise CommandError(
                    f"Can not remove alias {alias} as it does not exist"
                )
            db.session.delete(alias_db)
            db.session.commit()
            return await self.reply(context, "Removed reply alias", alias)
        trigger = unquote(trigger)
        reply_db = self.resolve_reply(context.guild, trigger)
        if not reply_db:
            raise CommandError(f"No such reply {trigger}")
        action = "Updated" if alias_db else "Added"
        alias_db = db.update_or_create(
            ReplyAlias,
            alias=alias,
            server_id=context.guild.id,
            trigger=reply_db.trigger,
            added_by=context.author.id,
            filter_keys=["alias", "server_id"],
        )
        db.session.commit()
        await self.reply(context, action, "reply alias", alias_db)
