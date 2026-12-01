import unittest

import pandas as pd

from scripts.reproduce_review_star_separation import matches_archived, rank_metrics


class ReviewStarSeparationTests(unittest.TestCase):
    def test_excluding_neutral_preserves_score_identity_and_ignores_unknown(self):
        probs = pd.Series([.1, .5, .4, .99], index=['high', 'neutral', 'low', 'unknown'])
        stars = pd.Series([2, 4, 3], index=['low', 'high', 'neutral'])
        full = rank_metrics(probs, stars)
        strict = rank_metrics(probs, stars[stars.ne(3)])
        self.assertEqual((full['roc_auc'], full['average_precision'], full['known_orders']), (.5, .5, 3))
        self.assertEqual((strict['roc_auc'], strict['average_precision'], strict['ap_above_constant']), (1, 1, .5))
        self.assertEqual(full['low_orders'], strict['low_orders'])
        with self.assertRaises(ValueError):
            rank_metrics(probs.drop('low'), stars)

    def test_archived_counts_and_nulls_are_exact_and_floats_use_absolute_tolerance(self):
        old = {'coverage': {'orders': 42}, 'metrics': {'TP': 1, 'precision': None, 'roc_auc': .5}}
        for key, value in [('TP', True), ('precision', 0), ('roc_auc', .500000001)]:
            actual = {'coverage': old['coverage'], 'metrics': dict(old['metrics'], **{key: value})}
            with self.subTest(key=key), self.assertRaises(ValueError):
                matches_archived(actual, old)
        matches_archived({'coverage': old['coverage'], 'metrics': dict(old['metrics'], roc_auc=.50000000001)}, old)
