"""Compare all 63 public purchase cards and their co-add alternative with the trained rankings."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from api.public_demo import load_snapshots, SNAPSHOTS
from scripts.evaluate_cart_recommendations import ROOT, digest_row
from scripts.purchase_coadd_ranking import fill_with_coadd


OUTPUT = ROOT / 'reports/mainline/public_purchase_comparison_verification_20261201.json'


def public_rankings(cards):
    """Derive the alternative using only the published cart and purchase seats."""
    result = {}
    for alias, card in sorted(cards.items()):
        rankings = card['rankings']
        original = [tuple(row) for row in rankings['purchase']]
        candidate, _, _ = fill_with_coadd(alias, original, [item for item, s in rankings['cart'] if s == 'coadd'])
        result[alias] = [original, candidate]
    return result


def summarize(result):
    counts, sources = Counter(), Counter()
    digest = sha256()
    for alias, (base, candidate) in sorted(result.items()):
        old_ids, new_ids = [i for i, _ in base], [i for i, _ in candidate]
        if set(old_ids) != set(new_ids):
            outcome = 'item_membership_changed'
        elif old_ids != new_ids:
            outcome = 'order_only_changed'
        elif base != candidate:
            outcome = 'sources_only_changed'
        else:
            outcome = 'identical_items_order_sources'
        counts[outcome] += 1
        sources.update(s for _, s in candidate)
        digest_row(digest, [alias, base, candidate])
    return {'public_cards': len(result), 'paired_lists': len(result) * 2,
            'checked_seats_with_rank_and_source': sum(len(slots) for pair in result.values() for slots in pair),
            'card_outcomes': {k: counts[k] for k in ('item_membership_changed', 'order_only_changed',
                                                      'sources_only_changed', 'identical_items_order_sources')},
            'candidate_sources': dict(sorted(sources.items())), 'all_alias_rankings_and_sources_sha256': digest.hexdigest()}


def verified_bindings(baskets):
    # Reuse each original alias allocator. Cart/purchase training state is already authenticated by the serving cache.
    from scripts.c1_demo_model import C1DemoModel
    from scripts.export_popular_product_recommendations import ALIAS_DIGEST, SOURCE_RECEIPT
    from scripts.export_returning_home_promotion_cases import PROMOTION_PRODUCTS, promotion_snapshot_with_aliases
    legacy = json.loads(SOURCE_RECEIPT.read_bytes())['aliases']
    if sha256(json.dumps(legacy, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != ALIAS_DIGEST:
        raise ValueError('Original product-case aliases differ')
    home = json.loads((SNAPSHOTS / 'popularity.json').read_bytes())
    browsing = C1DemoModel.load(ROOT)
    promotion, bindings = promotion_snapshot_with_aliases(products=True, product_inputs=(home, legacy, browsing, baskets))
    if promotion != json.loads(PROMOTION_PRODUCTS.read_bytes()) or len(bindings) != len(set(bindings.values())):
        raise ValueError('Promotion cards or the one-to-one alias mapping differ')
    return bindings


def study():
    from api.serving_cache import load_if_prepared
    from scripts.verify_local_purchase_comparison import reference

    _, cards = load_snapshots(SNAPSHOTS)
    public = public_rankings(cards)
    prepared = load_if_prepared(ROOT)
    if prepared is None:
        raise ValueError('First run python -m api.serving_cache --prepare to verify the frozen training cache')
    bindings = verified_bindings(prepared.baskets)
    raw_by_alias = {alias: raw for raw, alias in bindings.items()}
    state = prepared.baskets.serving_state()
    for alias, pair in public.items():
        seed = raw_by_alias[alias]
        expected = [[(bindings[item], source) for item, source in slots] for slots in reference(seed, state)]
        if pair != expected:
            raise ValueError('Public product purchase comparison differs from the independent trained ranking')
        exposed = {item for i in ('purchase', 'cart') for item, _ in cards[alias]['rankings'][i]}
        if any(item not in exposed for item, _ in pair[1]):
            raise ValueError('Candidate requires an unpublished product alias')
    report = summarize(public)
    if report['public_cards'] != 63 or report['checked_seats_with_rank_and_source'] != 1260:
        raise ValueError('Public frozen card coverage differs')
    return {**report, 'new_aliases': 0, 'training_cutoff_exclusive_utc': '2015-08-01T00:00:00Z',
            'method': 'Rebuild the established alias allocation from the original product, homepage, returning-home and '
                      'rank-promotion releases. Independently construct both lists from the frozen basket model. Verify '
                      'every slot against the same lists calculated using only the already-published product cards.',
            'scope': 'The 63 cards in the shared public catalog namespace. Each card counts once. These are training '
                     'rankings, not visitor impressions or measured purchases.', 'new_fits': 0, 'reserved_test_ranked_queries': 0}


def verify_public_cards():
    report = summarize(public_rankings(load_snapshots(SNAPSHOTS)[1]))
    published = json.loads(OUTPUT.read_bytes())
    if any(value != published.get(key) for key, value in report.items()):
        raise ValueError('Purchase comparisons calculated from the public cards differ from the frozen check')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--public-only', action='store_true', help='Verify public cards and fingerprints without training data.')
    args = parser.parse_args()
    if args.public_only:
        print(verify_public_cards()['card_outcomes'])
        return
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published purchase comparison aggregate differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(report['card_outcomes'])


if __name__ == '__main__':
    main()
