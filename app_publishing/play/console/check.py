from app_publishing.play.console import forms
from app_publishing.play.console.common import console_session
from app_publishing.play.console.state import update_state


def run_check(package, log=lambda message: print(message, flush=True)):
    with console_session(package, "check") as ctx:
        remaining = forms.remaining_declarations(ctx.page, ctx.login, ctx.app_id)
        forms.go(ctx.page, ctx.login, ctx.app_id, "content-rating-overview")
        rating_done = "IARC certificate ID" in ctx.page.evaluate("() => document.body.innerText")
    update_state(package, {"content_rating_done": rating_done, "declarations_remaining": remaining})
    log(f"Declarations still needing attention in Console: {remaining}")
    log(f"Content rating completed: {'yes' if rating_done else 'no'}")
    return remaining, rating_done
