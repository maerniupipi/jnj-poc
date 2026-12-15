"""生产模式下 Bootcamp 明文 HTTP 的放行开关：默认拒绝，显式配置才允许。"""

from __future__ import annotations

import pytest

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.lab_http.bootcamp import BootcampLabConfig

HTTP_URL = "http://203.0.113.10:8080/api/autobi/gateway/v2/lab"
HTTPS_URL = "https://lab.example.com/api/autobi/gateway/v2/lab"


def config(url: str, allow: bool) -> BootcampLabConfig:
    return BootcampLabConfig(
        endpoint_url=url, authorization="test-internal-secret", lab_ids={"actual": "DEMOSALES1"},
        allow_insecure_http=allow,
    )


def test_bootcamp_config_rejects_http_unless_explicitly_allowed() -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        config(HTTP_URL, allow=False)
    assert config(HTTP_URL, allow=True).allow_insecure_http is True
    assert config(HTTPS_URL, allow=False).endpoint_url == HTTPS_URL


def test_insecure_http_setting_defaults_off_and_is_explicit() -> None:
    # 开关是独立配置项：默认关闭，只有部署方显式打开才生效
    assert Settings().lab_allow_insecure_http is False
    assert Settings(lab_allow_insecure_http=True).lab_allow_insecure_http is True
