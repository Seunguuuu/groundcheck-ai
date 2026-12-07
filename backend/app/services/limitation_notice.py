"""High-precision standalone notice grammar, not general factuality detection."""
import re


def is_limitation_notice(text):
    if not isinstance(text,str) or not 5<=len(text.strip())<=500:
        return False
    text=text.strip()
    # Whole single sentence only. Unknown/mixed prose stays a fact target.
    if re.search(r'[,，;\n]|그리고|지만|사실은|명백|분명|하며|이고|이며|했고|했으며|있고|있으며|되며|되고|때문에|[가-힣]{2,}고\s',text):
        return False
    return bool(re.fullmatch(
        r'[^.!?。！？]{2,400}?(?:했는지|하였는지|되었는지|하는지|되는지|인지|있는지|없는지|여부)'
        r'(?:\s*여부)?(?:는|가|를|에\s*대해서는)?\s+'
        r'(?:(?:현재|지금|제공된|확보한|해당)\s*)?(?:근거(?:에서|로는|만으로는)\s*)?'
        r'(?:(?:직접|아직|명확히|충분히)\s+){0,2}'
        r'(?:확인|검증|판단|입증|확정)(?:하지\s*못(?:했습니다|했다)|할\s*수\s*없(?:습니다|다)|되지\s*않(?:았습니다|았다))'
        r'[.!。]?',text))
