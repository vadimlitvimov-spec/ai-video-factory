"""Small, deterministic helpers shared by the review pipeline; no external services."""
import json
from html.parser import HTMLParser


def cta_scenes(markup):
    """Recognize the FX.cta structure, not an arbitrary scene named 'cta'.

    This exempts only the empty-space heuristic. The visual critic still checks
    all actual defects and whether the approved template was altered.
    """
    class Cards(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.parts = [], {}

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            classes = set(attrs.get('class', '').split())
            scene, card = self.stack[-1][1:] if self.stack else (None, False)
            if 'clip' in classes and attrs.get('id'):
                scene, card = attrs['id'], False
            card = card or 'cta' in classes
            if card and scene:
                self.parts.setdefault(scene, set()).update(classes)
            if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
                self.stack.append((tag, scene, card))

        def handle_endtag(self, tag):
            for n in range(len(self.stack) - 1, -1, -1):
                if self.stack[n][0] == tag:
                    del self.stack[n:]
                    break

    parser = Cards()
    parser.feed(markup)
    return {s for s, parts in parser.parts.items() if {'cta', 'cta-key', 'cta-kicker', 'cta-sub'} <= parts}


def previous_issues(d, role, exclude=None):
    """Carry review findings across B-roll, prevoice and final passes as a regression checklist."""
    roles = ('prevoice', 'broll', 'visual') if role in ('prevoice', 'broll', 'visual') else (role,)
    paths = list((d / 'reviews' / 'history').glob('*.json')) + [d / 'reviews' / f'{r}.json' for r in roles]
    rows, reviews = {}, []
    for path in paths:
        if not path.is_file():
            continue
        review = json.loads(path.read_text(encoding='utf-8'))
        if review.get('review_role') not in roles:
            continue
        if exclude == (review.get('review_role'), review.get('binding')):
            continue
        # Current role files win ties; hashes and filenames have no chronological meaning.
        reviews.append((review.get('reviewed_at') or '', path.parent.name != 'history', review))
    for _, _, review in sorted(reviews, key=lambda r: (r[0], r[1])):
        for issue in review.get('issues', []):
            key = (issue.get('where'), issue.get('problem'))
            rows[key] = dict(issue, from_role=review['review_role'], previous_binding=review.get('binding'))
    return [rows[k] for k in sorted(rows, key=lambda k: (str(k[0]), str(k[1])))]
