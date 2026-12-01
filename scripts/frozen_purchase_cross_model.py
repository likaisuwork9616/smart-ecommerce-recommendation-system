"""Build the pre-month purchase graph once, independently of the transactions to be scored."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from scripts.audit_purchase_catalog_coverage_monthly import OUTPUT as CATALOG_REPORT, training_registry
from scripts.basket_demo_model import PURCHASE_REPORT
from scripts.evaluate_basket_category_fill import category_ranking
from scripts.evaluate_cart_popular_fill import popular_fill
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_july_basket_category_fill import OUTPUTS as JULY
from scripts.evaluate_june_purchase_fallbacks import OUTPUT as JUNE
from scripts.evaluate_purchase_baskets import build_baskets, build_lists, purchase_rows
from scripts.evaluate_purchase_category_to_item import OUTPUT as CROSS_REPORT, PERIODS, TRAIN_START, fit_directions, insert_cross_category


def expected_direct_hash(month):
    if month == '2015-06':
        return json.loads(JUNE.read_bytes())['independent_raw_ledger_check']['cobuy_pairs_sha256']
    if month == '2015-07':
        return json.loads(JULY['purchase'].read_bytes())['original_pair_training']['qualified_pairs_sha256']
    return json.loads((ROOT / PURCHASE_REPORT).read_bytes())['training']['qualified_pairs_sha256']


@dataclass
class FrozenPurchaseGraph:
    registry: set
    training_orders: set
    neighbors: dict
    popular: list
    by_category: dict
    directions: dict
    support: dict
    target_categories: dict
    receipt: dict

    @classmethod
    def load(cls, db, month):
        if month not in PERIODS:
            raise ValueError('Training can only use one of the frozen pre-month windows')
        _, cutoff, _ = PERIODS[month]
        window = TRAIN_START, cutoff
        registry, catalog = training_registry(db, cutoff)
        baskets, _ = build_baskets(purchase_rows(db, 'train', window=window))
        neighbors, popular, direct_fit = build_lists(baskets)
        counts = Counter(item for _, _, items in baskets for item in items)
        categories = {item: category_as_of(db, item, cutoff)[0] for item in popular}
        by_category = defaultdict(list)
        snapshot = sha256()
        for item in popular:
            category = categories[item]
            digest_row(snapshot, [item, counts[item], category])
            if category is not None and len(by_category[category]) < TOP_K + 1:
                by_category[category].append(item)
        support = {}
        directions, fit = fit_directions(baskets, categories, counts, qualified_support=support)
        frozen = json.loads(CROSS_REPORT.read_bytes())['months'][month]
        if (catalog != json.loads(CATALOG_REPORT.read_bytes())['months'][month]['training_catalog']
                or direct_fit['qualified_pairs_sha256'] != expected_direct_hash(month)
                or list(window) != frozen['training_utc_ms_start_inclusive_end_exclusive']
                or snapshot.hexdigest() != frozen['frozen_purchase_counts_and_categories_sha256']
                or fit != frozen['training']):
            raise ValueError('Training catalog, direct pairs, popularity, categories or cross support differs')
        receipt = {'training_utc_ms': list(window), 'training_catalog_sha256': catalog['ids_and_membership_sha256'],
                   'direct_pairs_sha256': direct_fit['qualified_pairs_sha256'],
                   'purchase_counts_and_categories_sha256': snapshot.hexdigest(),
                   'cross_directions_sha256': fit['qualified_direction_support_and_target_purchase_counts_sha256']}
        orders = {(int(v), int(tx)) for v, tx, _ in baskets}
        return cls(registry, orders, neighbors, popular[:TOP_K + 1], by_category, directions, support, categories, receipt)

    def rankings(self, seed, query_category):
        direct = self.neighbors.get(seed, ())
        popular = [item for item in self.popular if item != seed][:TOP_K]
        current = popular_fill(direct, popular, original='cobuy')
        same, prefix = category_ranking(seed, current, 'cobuy', self.popular, self.by_category.get(query_category, ()))
        candidate = insert_cross_category(seed, same, prefix, self.directions.get(query_category, ()))
        return current, same, candidate
