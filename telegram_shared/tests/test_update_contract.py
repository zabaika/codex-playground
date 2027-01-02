import json
from urllib.error import URLError

import pytest

from telegram_shared import bot_api
from telegram_shared.errors import TelegramApiError


def test_opt_in_only():
    seen = []

    def call(token, method, payload, **kwargs):
        seen.append((method, payload["allowed_updates"]))
        return []

    for options in ({}, {"callbacks": True}):
        bot_api.fetch_updates("fixture", 7, 3, api_call_func=call, **options)
    assert seen == [("getUpdates", ["message", "edited_message"]),
                    ("getUpdates", ["message", "edited_message", "callback_query"])]


def test_checkpoint(tmp_path):
    path = tmp_path / "offset"
    assert bot_api.load_offset(path) is None
    bot_api.save_offset(path, 42)
    assert json.loads(path.read_text()) == {"offset": 42}
    assert bot_api.load_offset(path) == 42
    for bad in ("{", "null", "{}", '{"offset":false}', '{"offset":-1}', '{"offset":"1"}'):
        path.write_text(bad)
        with pytest.raises(ValueError):
            bot_api.load_offset(path)


def test_invalid_checkpoint_file_types(tmp_path):
    path = tmp_path / "offset"
    target = tmp_path / "target"
    path.symlink_to(target)
    with pytest.raises((OSError, ValueError)):
        bot_api.load_offset(path)
    target.write_text('{"offset":43}')
    with pytest.raises((OSError, ValueError)):
        bot_api.load_offset(path)
    with pytest.raises((OSError, ValueError)):
        bot_api.load_offset(tmp_path)


def test_no_url_in_errors():
    def failed(req, **kwargs):
        raise URLError(req.full_url)

    with pytest.raises(TelegramApiError) as error:
        bot_api.api_call("sensitive-placeholder", "getUpdates", urlopen_func=failed)
    assert "sensitive-placeholder" not in str(error.value)
    assert error.value.__suppress_context__
