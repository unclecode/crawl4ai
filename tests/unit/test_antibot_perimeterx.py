from crawl4ai.antibot_detector import is_blocked

SENSOR = (
    "<script>window._pxAppId='PXu6b0qd2S'</script>"
    "<script src='/px/PXu6b0qd2S/init.js' async></script>"
)


def test_normal_page_with_perimeterx_sensor_is_not_blocked():
    body = "<h1>Headlamp</h1>" + "<p>Rechargeable headlamp with three light modes.</p>" * 200
    page = f"<html><head><title>Headlamp</title>{SENSOR}</head><body>{body}</body></html>"
    assert is_blocked(200, page) == (False, "")


def test_perimeterx_block_page_with_widget_is_blocked():
    page = (
        f"<html><head><title>Robot or human?</title>{SENSOR}</head>"
        "<body><h1>Robot or human?</h1><div id='px-captcha'></div></body></html>"
    )
    blocked, reason = is_blocked(200, page)
    assert blocked and reason == "PerimeterX block"


def test_perimeterx_widget_before_sensor_is_blocked():
    page = f"<html><body><div id='px-captcha'></div>{SENSOR}</body></html>"
    blocked, reason = is_blocked(200, page)
    assert blocked and reason == "PerimeterX block"
