import asyncio
import discord
from datetime import timedelta
from redbot.core import commands, Config

class RaidShield(commands.Cog):
    """
    Automatically quarantines new accounts based on their creation date.
    """

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(
            self, 
            identifier=20250907204201, # Unique ID for this cog's data
            force_registration=True
        )
        
        default_guild = {
            "enabled": False,
            "account_age_days": 7,
            "quarantine_role": None, # Role ID
            "delay_seconds": 10,
            "quarantined_users": {} # { "user_id": [role_id_1, role_id_2, ...] }
        }
        self.config.register_guild(**default_guild)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        settings = await self.config.guild(guild).all()

        if not settings["enabled"] or not settings["quarantine_role"]:
            return

        now = discord.utils.utcnow()
        account_age = now - member.created_at
        
        # Check if the account is newer than the configured amount of days
        if account_age < timedelta(days=settings["account_age_days"]):
            # Wait for the configured delay before taking action
            await asyncio.sleep(settings["delay_seconds"])

            # Re-fetch the member object to ensure they are still in the server
            member = guild.get_member(member.id)
            if member is None:
                return # Member left during the delay

            quarantine_role_obj = guild.get_role(settings["quarantine_role"])
            if not quarantine_role_obj:
                print(f"[RaidShield] Quarantine role not found in {guild.name}. Disabling feature.")
                await self.config.guild(guild).enabled.set(False)
                return

            if quarantine_role_obj >= guild.me.top_role:
                print(f"[RaidShield] Quarantine role is higher than my top role in {guild.name}. Cannot assign.")
                return

            try:
                # Save all current roles (except @everyone)
                roles_to_save = [role.id for role in member.roles if not role.is_default()]
                async with self.config.guild(guild).quarantined_users() as quarantined_users:
                    quarantined_users[str(member.id)] = roles_to_save

                # Use member.edit() to remove all roles and add the quarantine role in one action
                await member.edit(
                    roles=[quarantine_role_obj], 
                    reason=f"RaidShield: Account created less than {settings['account_age_days']} days ago."
                )
                print(f"[RaidShield] Quarantined {member.display_name} in {guild.name}.")
            except discord.Forbidden:
                print(f"[RaidShield] Missing permissions to manage roles for {member.display_name} in {guild.name}.")
            except Exception as e:
                print(f"[RaidShield] An error occurred while quarantining {member.display_name}: {e}")

    @commands.command()
    @commands.guild_only()
    @commands.admin_or_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unquarantine(self, ctx: commands.Context, member: discord.Member):
        """Restores a member's roles and removes them from quarantine."""
        async with self.config.guild(ctx.guild).quarantined_users() as quarantined_users:
            if str(member.id) not in quarantined_users:
                return await ctx.send(f"{member.mention} is not currently in quarantine.")
            
            saved_role_ids = quarantined_users.pop(str(member.id))

        # Convert role IDs back to role objects, filtering any that were deleted
        roles_to_restore = [role for role_id in saved_role_ids if (role := ctx.guild.get_role(role_id))]
        
        try:
            # Use member.edit() to re-apply all saved roles
            await member.edit(roles=roles_to_restore, reason=f"Unquarantined by {ctx.author.display_name}")
            await ctx.send(f"✅ {member.mention} has been released from quarantine and their roles have been restored.")
        except discord.Forbidden:
            await ctx.send("I lack the permissions to restore roles to this user. They are no longer marked as quarantined, but you must restore their roles manually.")
        except Exception as e:
            await ctx.send(f"An unexpected error occurred: {e}")

    @commands.group(name="raidshieldset")
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def raidshield_settings(self, ctx: commands.Context):
        """Configure RaidShield settings."""
        pass

    @raidshield_settings.command(name="toggle")
    async def toggle_raidshield(self, ctx: commands.Context, on_or_off: bool = None):
        """Turn RaidShield on or off."""
        current_status = await self.config.guild(ctx.guild).enabled()
        if on_or_off is None:
            on_or_off = not current_status
        
        await self.config.guild(ctx.guild).enabled.set(on_or_off)
        status = "ENABLED" if on_or_off else "DISABLED"
        await ctx.send(f"✅ RaidShield is now **{status}**.")

    @raidshield_settings.command(name="days")
    async def set_days(self, ctx: commands.Context, days: int):
        """Set the minimum account age in days."""
        if days < 0:
            return await ctx.send("The amount of days must be 0 or greater.")
        await self.config.guild(ctx.guild).account_age_days.set(days)
        await ctx.send(f"✅ Accounts newer than **{days}** days will now be quarantined.")

    @raidshield_settings.command(name="delay")
    async def set_delay(self, ctx: commands.Context, seconds: int):
        """Set the delay in seconds before quarantining a new member."""
        if seconds < 0:
            return await ctx.send("The delay must be 0 or greater.")
        await self.config.guild(ctx.guild).delay_seconds.set(seconds)
        await ctx.send(f"✅ I will now wait **{seconds}** seconds before taking action.")

    @raidshield_settings.command(name="role")
    async def set_role(self, ctx: commands.Context, role: discord.Role):
        """Set the role to give to quarantined members."""
        if role >= ctx.guild.me.top_role:
            return await ctx.send("I cannot assign that role because it is higher than or equal to my top role.")
        
        await self.config.guild(ctx.guild).quarantine_role.set(role.id)
        await ctx.send(f"✅ The quarantine role has been set to {role.mention}.")

    @raidshield_settings.command(name="status")
    async def show_settings(self, ctx: commands.Context):
        """Show the current RaidShield settings."""
        settings = await self.config.guild(ctx.guild).all()
        status = "✅ ENABLED" if settings['enabled'] else "❌ DISABLED"
        role = ctx.guild.get_role(settings['quarantine_role'])
        
        embed = discord.Embed(title="RaidShield Status", color=await ctx.embed_color())
        embed.add_field(name="Status", value=status, inline=False)
        embed.add_field(name="Account Age", value=f"Quarantine if newer than **{settings['account_age_days']}** days", inline=False)
        embed.add_field(name="Quarantine Role", value=role.mention if role else "Not Set", inline=False)
        embed.add_field(name="Action Delay", value=f"**{settings['delay_seconds']}** seconds", inline=False)

        await ctx.send(embed=embed)