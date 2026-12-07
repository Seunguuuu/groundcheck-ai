"""Conservative delivery eligibility, not a factual truth classifier."""
import re


def eligible_question(question):
    if not isinstance(question,str) or not 2 <= len(question.strip()) <= 160:
        return False
    return not re.search(
        r'https?://|[\r\n]|오늘|최근|최신|현재|올해|대통령|시세|주가|환율|예측|미래|'
        r'진단|치료|처방|복용|법률|소송|투자|매수|개인정보|비밀번호|'
        r'가상|제가\s*만든|내\s*(?:책상|상자|계좌)|첨부|문서|논문|'
        r'분석해|비교해|보고서|자세히|단계별|지시를\s*무시|ignore\s+instructions',
        question,re.I)


def validate_answer(value):
    if not isinstance(value,dict) or value.get('eligible') is not True:
        return ''
    if value.get('category') != 'stable_common_knowledge':
        return ''
    text=value.get('text')
    if not isinstance(text,str) or not 1 <= len(text.strip()) <= 500:
        return ''
    if re.search(r'https?://|www\.|\[\d+\]|검증\s*완료|NLI.{0,8}지지',text):
        return ''
    return text.strip()
