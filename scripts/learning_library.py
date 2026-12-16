"""Local learned-textbook library; immutable run snapshots retain original page provenance."""
from pathlib import Path
import hashlib,json,re,shutil,threading,time
import fitz
from functools import lru_cache
from kg_bundle import digest
from stable_qwen import atomic_json
_LOCK=threading.RLock()

@lru_cache(maxsize=24)
def _publisher_toc(path,mtime,size):
    with fitz.open(path) as doc:return doc.get_toc()

def publisher_heading(pdf,page):
    """Resolve the actual publisher outline, including appendices old catalogs omitted."""
    pdf=Path(pdf)
    if not pdf.is_file():return []
    stat=pdf.stat();stack={}
    for level,title,start in _publisher_toc(str(pdf),stat.st_mtime_ns,stat.st_size):
        if start<1:continue
        if start>page:break
        stack={k:v for k,v in stack.items() if k<level};stack[level]=title.strip()
    return [stack[k] for k in sorted(stack)]


def is_answer_appendix(pdf,page):
    """Use the publisher's outline when the search catalog omits back matter."""
    return any(re.search(r'^(?:Answer Key|Answers|Appendix\s+[A-Z]\s+Answers)(?:\b|$)', label,re.I)
               for label in publisher_heading(pdf,page))

class LearningLibrary:
    def __init__(self,run_root):
        self.root=Path(run_root)/'_library';self.books=self.root/'books'
    def get(self,book_id):
        if len(book_id)!=64 or any(c not in '0123456789abcdef' for c in book_id):raise ValueError('Unknown textbook')
        path=self.books/book_id/'book.json'
        if not path.is_file():raise ValueError('Unknown textbook')
        book=json.loads(path.read_text())
        if not book.get('color') or book.get('color_policy')!='cover_hue_accessible_luminance_v2':
            from book_palette import palette
            book.update(palette(path.parent/'source.pdf'))
        return book
    def list(self,include_archived=False):
        with _LOCK:return sorted([b for p in self.books.glob('*/book.json') if (b:=self.get(p.parent.name)) and (include_archived or not b.get('archived',False))],key=lambda b:(b['added_at'],b['id']))
    def pdf(self,book_id):
        self.get(book_id);return self.books/book_id/'source.pdf'
    def register(self,path,filename,title='',course=''):
        path=Path(path)
        if path.stat().st_size>256*1024*1024:raise ValueError('PDF exceeds 256 MiB')
        with fitz.open(path) as doc:
            if not doc.is_pdf or doc.needs_pass or not len(doc):raise ValueError('읽을 수 있는 PDF 교재를 선택해 주세요.')
            count=len(doc);metadata=doc.metadata or {};detected=metadata.get('title','')
        identifier=digest(path)
        with _LOCK:
            folder=self.books/identifier
            if (folder/'book.json').is_file():
                book=self.get(identifier);book['archived']=False;atomic_json(folder/'book.json',book);return dict(book,already_registered=True)
            folder.mkdir(parents=True,exist_ok=True);shutil.copy2(path,folder/'source.pdf')
            filename=Path(filename.replace('\\','/')).name
            book=dict(id=identifier,title=(title.strip() or (detected if 0<len(detected)<140 else '') or Path(filename).stem)[:180],filename=filename,course=course.strip()[:120],pages=count,added_at=time.time())
            from book_palette import palette
            book.update(palette(folder/'source.pdf'))
            atomic_json(folder/'book.json',book)
            return book
    def update(self,book_id,title,course,archived=None):
        with _LOCK:
            book=self.get(book_id)
            if not title.strip():raise ValueError('교재 이름을 입력해 주세요.')
            if archived is not None:book['archived']=archived
            book.update(title=title.strip()[:180],course=course.strip()[:120]);atomic_json(self.books/book_id/'book.json',book);return book
    def compose(self,run,ids):
        """The combined PDF is an internal coordinate space, never a merged identity."""
        ids=list(dict.fromkeys(ids))
        if not ids:raise ValueError('책장에 배운 교재를 먼저 추가해 주세요.')
        books=[self.get(i) for i in ids];run=Path(run);(run/'inputs').mkdir(parents=True,exist_ok=True)
        target=run/'inputs/textbook.pdf';snapshot=[];offset=0
        collection_key=hashlib.sha256(json.dumps([(b['id'],b['title']) for b in books],ensure_ascii=False).encode()).hexdigest()
        collection=self.root/'collections'/collection_key
        collection.mkdir(parents=True,exist_ok=True)
        cached=collection/'textbook.pdf'
        if len(books)==1:shutil.copy2(self.pdf(ids[0]),target)
        elif cached.is_file():shutil.copy2(cached,target)
        else:
            with fitz.open() as combined:
                toc=[]
                for book in books:
                    with fitz.open(self.pdf(book['id'])) as doc:
                        combined.insert_pdf(doc,links=False);toc.append([1,book['title'],offset+1])
                        toc.extend([max(2,level+1),title,page+offset] for level,title,page in doc.get_toc() if page>0)
                        offset+=len(doc)
                combined.set_toc(toc);combined.save(target,garbage=0,deflate=False)
            with _LOCK:
                if not cached.exists():shutil.copy2(target,cached)
                else:shutil.copy2(cached,target)
        offset=0
        for book in books:
            snapshot.append(dict(book,offset=offset));offset+=book['pages']
        atomic_json(run/'inputs/textbook_sources.json',dict(version=1,books=snapshot,collection_key=collection_key,textbook_sha256=digest(target)))
        return snapshot


def source_book(run,page):
    path=Path(run)/'inputs/textbook_sources.json'
    if not path.is_file():return None
    value=json.loads(path.read_text())
    for book in value['books']:
        if book['offset']<page<=book['offset']+book['pages']:
            try:current=LearningLibrary(Path(run).parent).get(book['id'])
            except ValueError:current=book
            return dict(id=book['id'],title=current['title'],course=current['course'],page=page-book['offset'],pages=book['pages'],offset=book['offset'],color=current.get('color',book.get('color','#3578ad')))
    return None


def describe_sources(run,value):
    """Annotate response copies, leaving saved scientific judgments untouched."""
    if isinstance(value,dict):
        page=value.get('pdf_page')
        if value.get('source')=='base' and type(page) is int:
            book=source_book(run,page)
            if book:
                value['textbook']=book
                heading=publisher_heading(LearningLibrary(Path(run).parent).pdf(book['id']),book['page'])
                if heading:value['heading_path']=[book['title'],*heading]
        for child in list(value.values()):describe_sources(run,child)
    elif isinstance(value,list):
        for child in value:describe_sources(run,child)
    return value


def ensure_catalog(run):
    """Build per-book catalogs, merge coordinate references; never stop at book one's index."""
    run=Path(run);snapshot=run/'inputs/textbook_sources.json'
    if not snapshot.is_file():return
    binding=json.loads(snapshot.read_text());books=binding['books'];binding.setdefault('collection_key',hashlib.sha256(json.dumps([(b['id'],b['title']) for b in books],ensure_ascii=False).encode()).hexdigest());destination=run/'analysis/document_background/catalog'
    if (destination/'catalog_manifest.json').is_file():return
    library=LearningLibrary(run.parent)
    cache=library.root/'collections'/binding['collection_key']/'catalog'
    if (cache/'catalog_manifest.json').is_file():
        shutil.copytree(cache,destination,dirs_exist_ok=True)
        index_cache=cache.parent/'requirement_sparse_index'
        if (index_cache/'manifest.json').is_file():shutil.copytree(index_cache,destination.parent/'requirement_sparse_index',dirs_exist_ok=True)
        return
    from openstax_catalog import build
    fields=['outline_sections','concept_dictionary','glossary_entries','index_entries','unresolved_page_references']
    merged={k:[] for k in fields};ranges=[];mapping={}
    for book in books:
        folder=library.books/book['id'];catalog=folder/'catalog';catalog.mkdir(exist_ok=True)
        if not (catalog/'catalog_manifest.json').exists():
            if digest(folder/'source.pdf')!=book['id']:raise ValueError('Library textbook source identity changed')
            from textbook_catalog import build as build_uploaded
            build_uploaded(folder/'source.pdf',catalog)
        manifest=json.loads((catalog/'catalog_manifest.json').read_text());offset=book['offset'];prefix=book['id'][:16]+'_'
        stop=min((r[0] for r in manifest.get('regions',{}).values()),default=book['pages']+1)
        ranges.append([offset+1,offset+min(book['pages'],stop-1)])
        merged['outline_sections'].append(dict(section_id=prefix+'root',level=1,title=book['title'],start_pdf_page=offset+1,end_pdf_page=offset+book['pages'],parent_section_id=None))
        def shifted(value,key=''):
            if isinstance(value,list):return [shifted(v,key) for v in value]
            if isinstance(value,dict):return {k:shifted(v,k) for k,v in value.items()}
            if type(value) is int and key in {'pdf_page','source_pdf_page','start_pdf_page','end_pdf_page'}:return value+offset
            if isinstance(value,str) and (key.endswith('_id') or key.endswith('_ids')):return prefix+value
            return value
        for name in fields:
            for line in (catalog/(name+'.jsonl')).read_text().splitlines():
                if not line.strip():continue
                row=shifted(json.loads(line))
                if name=='outline_sections':row['level']+=1;row['parent_section_id']=row.get('parent_section_id') or prefix+'root'
                merged[name].append(row)
        for printed,pages in json.loads((catalog/'printed_page_map.json').read_text()).items():mapping.setdefault(printed,[]).extend(p+offset for p in pages)
    destination.mkdir(parents=True,exist_ok=True)
    for name,rows in merged.items():(destination/(name+'.jsonl')).write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows))
    atomic_json(destination/'printed_page_map.json',mapping)
    atomic_json(destination/'catalog_manifest.json',dict(pdf_sha256=digest(run/'inputs/textbook.pdf'),regions={'end':[sum(b['pages'] for b in books)+1,sum(b['pages'] for b in books)+1]},body_ranges=ranges,books=[b['id'] for b in books],parser='per-book publisher catalog union with original page provenance'))
    with _LOCK:shutil.copytree(destination,cache,dirs_exist_ok=True)


def cache_sparse_index(pdf,folder):
    """Reuse a collection's deterministic sparse index for the next paper."""
    pdf,folder=Path(pdf),Path(folder);run=pdf.parent.parent
    path=run/'inputs/textbook_sources.json'
    if not path.is_file():return
    binding=json.loads(path.read_text());binding.setdefault('collection_key',hashlib.sha256(json.dumps([(b['id'],b['title']) for b in binding['books']],ensure_ascii=False).encode()).hexdigest());destination=LearningLibrary(run.parent).root/'collections'/binding['collection_key']/'requirement_sparse_index'
    with _LOCK:shutil.copytree(folder,destination,dirs_exist_ok=True)


def previous_paper_run(run):
    """Only explicit re-analysis lineage with byte-identical paper can seed paper-only work."""
    import uuid
    run=Path(run)
    try:
        identifier=json.loads((run/'job.json').read_text()).get('previous_run','')
        if str(uuid.UUID(identifier))!=identifier:return None
        previous=run.parent/identifier
        if digest(previous/'inputs/paper.pdf')!=digest(run/'inputs/paper.pdf'):return None
        return previous
    except (ValueError,OSError,TypeError):return None


def paper_response_seed(run):
    previous=previous_paper_run(run)
    if previous is None:return None
    try:
        analysis=previous/'analysis';pointer=analysis/'events_current.json'
        folder=(analysis/json.loads(pointer.read_text())['directory']).resolve() if pointer.is_file() else (analysis/'events').resolve()
        if not folder.is_relative_to(analysis.resolve()):return None
        cache=folder/'qwen_requests/none'
        return cache if cache.is_dir() else None
    except (ValueError,OSError,KeyError):return None


def inherit_paper_reviews(run):
    """Consumers still validate source IDs and prompt fingerprints before reusing reports."""
    previous=previous_paper_run(run)
    if previous is None:return
    inherited=[]
    for stage in ['paper_content_roles','paper_claim_relations']:
        src=previous/'analysis'/stage;dest=Path(run)/'analysis'/stage
        if (src/'report.json').is_file() and not dest.exists():
            dest.mkdir(parents=True)
            for name in ['report.json','editorial_reviews.json']:
                if (src/name).is_file():shutil.copy2(src/name,dest/name)
            inherited.append(stage)
    atomic_json(Path(run)/'analysis/paper_cache_lineage.json',dict(previous_run=previous.name,paper_sha256=digest(Path(run)/'inputs/paper.pdf'),inherited=inherited,policy='paper_only; source/prompt validation required; textbook judgments not inherited'))
