"""Figure-grounded ranking signals, not a novelty detector or image interpretation."""
from functools import lru_cache
from pathlib import Path
import re
import unicodedata

from paper_figures import inventory,callouts
from evidence_sentences import split_sentences
from kg_bundle import digest

RESULT=re.compile(r'\b(?:show(?:ed|s)?|found|reveals?|demonstrat(?:e|es|ed)|indicat(?:e|es|ed)|suggest(?:s|ed)?|conclud(?:e|es|ed)|result(?:s|ed)?|whereas|in contrast|greater|enhanc(?:e|es|ed)|increas(?:e|es|ed)|decreas(?:e|es|ed)|sensitive|required|requires)\b',re.I)
PROCEDURE=re.compile(r'\b(?:incubat(?:e|ed|ion)|purifi(?:ed|cation)|aliquots?|reagents?|buffer|centrifug|manufacturer|room temperature|ANOVA|submitted|analy[sz](?:ed|es|is)|independent variables)\b',re.I)
FINDING=re.compile(r'\b(?:show(?:ed|s)?|found|reveals?|demonstrat(?:e|es|ed)|indicat(?:e|es|ed)|suggest(?:s|ed)?|conclud(?:e|es|ed)|whereas|greater|higher|lower|enhanc(?:e|es|ed)|increas(?:e|es|ed)|decreas(?:e|es|ed)|sensitive|required|requires)\b',re.I)
BACKGROUND=re.compile(r'\b(?:previous(?:ly)?|earlier studies|prior work|has been (?:shown|reported)|were previously)\b',re.I)


def normalized(text):
    return ' '.join(unicodedata.normalize('NFKC',text).lower().split())


@lru_cache(maxsize=12)
def _extract(path,mtime,size):
    from paper_structure import structure_paper
    from run_demo_pipeline import extract_blocks
    blocks,_=extract_blocks(Path(path));structure=structure_paper(Path(path),blocks)
    figures=inventory(structure,digest(path));available={f['id'] for f in figures if f['kind']=='figure'};evidence=[]
    for f in figures:
        if f['id'] not in available:continue
        # The caption's claim/heading carries more selection information than
        # long panel-by-panel reagent and incubation details.
        text=re.sub(r'^(?:Fig(?:ure)?\.?|Table)\s*S?\d+\s*[.:]?\s*','',f['source']['quote'],flags=re.I)
        intro=split_sentences(text)
        if intro:evidence.append(dict(id=f['id']+':caption',figure_ids=[f['id']],kind='caption_claim',text=intro[0],strength=1.0,pdf_page=f['source']['pdf_page']))
    for block in structure['paragraphs']:
        if block.get('section_role') not in {'body','abstract'}:continue
        for i,sentence in enumerate(split_sentences(block['text'])):
            refs=[f for f in callouts(sentence) if f in available]
            if not refs:continue
            result=bool(RESULT.search(sentence));procedure=bool(PROCEDURE.search(sentence));prior=bool(BACKGROUND.search(sentence))
            strength=.2 if prior or (procedure and not FINDING.search(sentence)) else .95 if result else .5
            evidence.append(dict(id=block['unit_id']+':'+str(i),figure_ids=refs,kind='body_result' if result and not prior else 'body_reference',text=sentence,strength=strength,pdf_page=block['page_1_based'],unit_id=block['unit_id']))
    return dict(status='available' if figures else 'no_located_captions',abstract=structure.get('abstract',{}),figures=figures,evidence=evidence,
                basis='caption_claims_and_body_interpretation_text_not_image_or_verified_novelty')


def extract_figure_evidence(path):
    path=Path(path)
    try:
        stat=path.stat();return _extract(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
    except (OSError,ValueError,RuntimeError):
        return dict(status='unavailable',figures=[],evidence=[],basis='figure_text_not_available')


def score_figures(rows,context):
    """TF-IDF alignment to caption claims and figure-linked result statements.

    Mentioning Fig. itself earns nothing; long methods lists are discounted.
    Every positive score retains the exact source evidence behind it.
    """
    evidence=(context or {}).get('evidence',[])
    if not rows or not evidence:return {},{}
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    texts=[normalized(r['quote']) for r in rows]+[normalized(e['text']) for e in evidence]
    try:matrix=TfidfVectorizer(stop_words='english',ngram_range=(1,2),sublinear_tf=True).fit_transform(texts)
    except ValueError:return {},{}
    characters=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),max_features=20000,sublinear_tf=True).fit_transform(texts)
    similarity=.6*cosine_similarity(matrix[:len(rows)],matrix[len(rows):])+.4*cosine_similarity(characters[:len(rows)],characters[len(rows):])
    pairwise=cosine_similarity(matrix[:len(rows)])
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    words=lambda s:set(re.findall(r'[a-z][a-z0-9-]{2,}',normalized(s)))-ENGLISH_STOP_WORDS-{'figure','fig','table','data','results','study','using','used'}
    row_words=[words(r['quote']) for r in rows];evidence_words=[words(e['text']) for e in evidence]
    out={};duplicates={}
    for i,row in enumerate(rows):
        candidates=[]
        for j,e in enumerate(evidence):
            # No credit for one shared generic word or the reference number.
            common=row_words[i]&evidence_words[j]
            if len(common)<2:continue
            # Caption paraphrases are shorter than the supporting paragraph.
            # Saturation avoids rewarding an almost verbatim repeat much more
            # than a well-aligned abstract formulation of that same finding.
            value=min(1,float(similarity[i,j])/.35)*e['strength']
            if value>0:candidates.append((value,e))
        candidates.sort(key=lambda item:(-item[0],item[1]['id']))
        selected=candidates[:3]
        types=set((context or {}).get('types_by_proposition',{}).get(row['proposition_id'],[]))
        method_only=bool(types) and types<={'procedure','recommendation','definition'} and not re.search(r'\b(?:novel|new|we propose|we introduce|engineer(?:ed)?|we developed)\b',row['quote'],re.I)
        out[row['proposition_id']]=dict(score=selected[0][0] if selected else 0,
            figure_ids=list(dict.fromkeys(f for _,e in selected for f in e['figure_ids'])),
            evidence=[dict(e,similarity=round(value,6)) for value,e in selected])
        if method_only:
            out[row['proposition_id']]['score']*=.25
            out[row['proposition_id']]['scope_note']='method_or_definition_only_not_a_new_result_assertion'
        duplicates[row['proposition_id']]={other['proposition_id']:max(float(pairwise[i,j]),len(row_words[i]&row_words[j])/max(1,min(len(row_words[i]),len(row_words[j])))) for j,other in enumerate(rows)}
    return out,duplicates
