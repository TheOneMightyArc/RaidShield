from .raidshield import RaidShield

async def setup(bot):
    await bot.add_cog(RaidShield(bot))