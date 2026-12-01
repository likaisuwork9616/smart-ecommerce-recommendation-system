"""Purchase list with an optional direct co-add layer before purchase popularity."""
from scripts.evaluate_cart_recommendations import TOP_K


def fill_with_coadd(seed, original, neighbors):
    """Keep the purchase prefix, insert direct cart pairs, then keep the original popular order."""
    direct = sum(source == 'cobuy' for _, source in original)
    prefix, suffix = original[:direct], original[direct:]
    original_ids = {item for item, _ in original}
    if (len(original) != TOP_K or len(original_ids) != TOP_K or seed in original_ids
            or any(source != 'cobuy' for _, source in prefix) or any(source != 'popular' for _, source in suffix)):
        raise ValueError('Invalid original purchase prefix, popularity suffix, seed, or number of unique slots')
    slots = list(prefix)
    used = {seed, *(item for item, _ in prefix)}
    for item in neighbors:
        if len(slots) == TOP_K:
            break
        if item not in used:
            slots.append((item, 'coadd'))
            used.add(item)
    coadd_count = len(slots) - direct
    # Inserting unique products cannot require a popular item below the old ten.
    slots.extend((item, source) for item, source in suffix if item not in used)
    return slots[:TOP_K], direct, coadd_count
