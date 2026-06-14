from subtitle_overlay.text_filter import mask_sensitive_text, normalize_words


def test_normalize_words_removes_empty_and_duplicates():
    assert normalize_words([" 测试 ", "", "test", "TEST", "测试"]) == ["测试", "test"]


def test_masks_chinese_and_japanese_continuous_text():
    result = mask_sensitive_text("这里有敏感词と禁止語", ["敏感词", "禁止語"])
    assert result.text == "这里有***と***"
    assert result.matches == 2


def test_ascii_words_are_case_insensitive_with_boundaries():
    result = mask_sensitive_text("Bad badger BAD bad.", ["bad"])
    assert result.text == "*** badger *** ***."
    assert result.matches == 3


def test_longest_overlapping_word_wins():
    result = mask_sensitive_text("这是敏感词", ["敏感", "敏感词"])
    assert result.text == "这是***"
    assert result.matches == 1


def test_disabled_or_empty_filter_keeps_text():
    assert mask_sensitive_text("bad", ["bad"], enabled=False).text == "bad"
    assert mask_sensitive_text("bad", []).text == "bad"
