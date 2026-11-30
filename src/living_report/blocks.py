"""Replace named blocks of a Markdown file without rewriting the rest of it."""
import re

_OPEN = '<!-- block:{} -->'
_CLOSE = '<!-- /block:{} -->'
_ID = r'[A-Za-z0-9_.\-]+'


def block(block_id, content):
    return f"{_OPEN.format(block_id)}\n{content.strip()}\n{_CLOSE.format(block_id)}"


def block_ids(text):
    return re.findall(rf'<!-- block:({_ID}) -->', text)


def _pattern(block_id):
    return re.compile(re.escape(_OPEN.format(block_id)) + r'\n(.*?)\n' + re.escape(_CLOSE.format(block_id)), re.S)


def read_block(text, block_id):
    match = _pattern(block_id).search(text)
    if match is None:
        raise KeyError(f'no block {block_id!r}')
    return match.group(1)


def replace_block(text, block_id, content):
    """Return text with one block's body replaced. A missing block is an error, never an append."""
    pattern = _pattern(block_id)
    if pattern.search(text) is None:
        raise KeyError(f'no block {block_id!r}')
    return pattern.sub(lambda _: block(block_id, content), text, count=1)
