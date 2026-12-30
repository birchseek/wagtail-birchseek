import logging

from wagtail import hooks

from .head import add_head_tags

logger = logging.getLogger("birchseek")


@hooks.register("on_serve_page")
def serve_with_head_tags(serve):
    def wrapper(page, request, args, kwargs):
        response = serve(page, request, args, kwargs)

        def add(rendered):
            try:
                add_head_tags(page, rendered)
            except Exception:
                # A reader gets the page also when the tags fail.
                logger.exception("BirchSeek could not add the head tags of page %s", page.pk)

        if hasattr(response, "add_post_render_callback"):
            response.add_post_render_callback(add)
        else:
            add(response)
        return response

    return wrapper
