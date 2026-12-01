"""Export fixed August examples of a three-list miss rescued and an existing same-category hit lost."""
import argparse
import json

from scripts.evaluate_purchase_category_to_item import CROSS, OUTPUT as REPORT, study
from scripts.export_purchase_fallback_examples import DEST


def public_case(name, seed, targets, category, training_categories, support, baseline, candidate, old, new,
                *, middle=None, middle_hit=None):
    ordered_targets = sorted(targets, key=int)
    ordered = dict.fromkeys([seed, *ordered_targets, *(i for i, _ in baseline), *(i for i, _ in (middle or ())),
                             *(i for i, _ in candidate)])
    prefix = {'cross-gain': 'X', 'cross-loss': 'Y', 'served-gain': 'P', 'served-loss': 'Q'}[name]
    names = {item: f'{prefix}{n:02d}' for n, item in enumerate(ordered, 1)}
    categories = {category: 'C01'}

    def arm(slots, first):
        public = []
        for rank, (item, source) in enumerate(slots, 1):
            row = {'rank': rank, 'item': names[item], 'source': source, 'in_transaction_targets': item in targets}
            if source == CROSS:
                target_category = training_categories[item]
                count = support[category, item]
                if category is None or target_category in (None, category) or count < 2:
                    raise ValueError('Published cross-category seat lacks its training evidence')
                alias = categories.setdefault(target_category, f'C{len(categories) + 1:02d}')
                row.update(target_training_category=alias, supporting_training_visitors=count)
            public.append(row)
        return {'first_hit_rank': first, 'slots': public}

    record = {'schema_version': 1, 'month': '2015-08', 'comparison': 'cross_category', 'case': name,
              'seed': names[seed], 'seed_query_category': categories[category],
              'transaction_targets': [names[i] for i in ordered_targets],
              'baseline': arm(baseline, old), 'candidate': arm(candidate, new)}
    if middle is not None:
        record.update(comparison='served_cross', same_category=arm(middle, middle_hit))
    return record


class Selection:
    def __init__(self):
        self.eligible = {'cross-gain': 0, 'cross-loss': 0}
        self.priorities = {}
        self.examples = {}

    def observe(self, *, key, when, targets, category, training_categories, cross_support, original, coadd,
                baseline, candidate, old, new, **_):
        if old is None and new is not None and candidate[new - 1][1] == CROSS and all(
            targets.isdisjoint(item for item, _ in slots) for slots in (original, coadd)
        ):
            name = 'cross-gain'
        elif old is not None and new is None:
            name = 'cross-loss'
        else:
            return
        self.eligible[name] += 1
        priority = (len(targets), when, key)
        if name not in self.priorities or priority < self.priorities[name]:
            self.priorities[name] = priority
            self.examples[name] = public_case(name, str(key[2]), targets, category, training_categories,
                                               cross_support, baseline, candidate, old, new)


def export():
    frozen = json.loads(REPORT.read_bytes())
    selection = Selection()
    rebuilt = study(observer_factory=lambda month: selection.observe if month == '2015-08' else None)
    if rebuilt != frozen:
        raise ValueError('The complete frozen purchase-category development report differs')
    august = frozen['months']['2015-08']
    pair = august['paired']
    expected = {'cross-gain': august['previous_three_list_misses']['rescued'], 'cross-loss': pair['baseline_only_lost']}
    if selection.eligible != expected or set(selection.examples) != set(expected):
        raise ValueError('The selected examples do not reconcile with all August gains and losses')
    for name, record in selection.examples.items():
        record['development_month'] = {
            'scored_queries': pair['scored_queries'], 'gained': pair['candidate_only_gained'],
            'lost': pair['baseline_only_lost'], 'eligible_examples': expected[name],
            'rescued_three_list_misses': expected['cross-gain'],
            'paired_roster_rankings_sha256': august['category_baseline_and_cross_candidate_slots_sources_targets_sha256'],
        }
    return selection.examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    for name, record in export().items():
        path = DEST / (name + '.json')
        if args.check:
            if json.loads(path.read_bytes()) != record:
                raise SystemExit(f'Archived example differs from {path.name}')
        else:
            path.write_text(json.dumps(record, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
        print(name, record['baseline']['first_hit_rank'], record['candidate']['first_hit_rank'])


if __name__ == '__main__':
    main()
