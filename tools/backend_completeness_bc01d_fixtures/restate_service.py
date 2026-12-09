import restate
counter = restate.VirtualObject('Counter')
@counter.handler()
async def add(ctx: restate.ObjectContext, value: int) -> int:
    n = (await ctx.get('n') or 0) + value
    ctx.set('n', n)
    return n
@counter.handler()
async def read(ctx: restate.ObjectContext) -> int:
    return await ctx.get('n') or 0
app = restate.app(services=[counter])
