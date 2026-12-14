"""Question retrieval remains distinct from verified explained source spans."""
from pathlib import Path
import sys,tempfile,unittest,sqlite3
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from background_gap_repair import validate_plan,target_parts,resolve_parts,candidates

class GapRepairTests(unittest.TestCase):
    def fixture(self):
        target=dict(id='t',event_id='e',quote='Participants received caffeine or placebo.',source_context='A memory experiment.',frames=[dict(roles=[dict(text='caffeine'),dict(text='placebo')])])
        requirement=dict(target='t',anchor='a generated search paraphrase',label='experimental control',question='위약과 대조 조건은 어떤 비교를 가능하게 하는가?',intent='how',terms=['placebo control','experimental comparison'],type='procedure')
        return target,requirement
    def test_search_anchor_fallback_never_turns_into_positive_coverage(self):
        target,r=self.fixture();row=validate_plan(dict(requirements=[r]),{'t':target})[0]
        self.assertEqual(row['anchor_basis'],'whole_target_context')
        self.assertEqual(row['anchor'],target['quote']);self.assertNotIn('source',row)
        why=dict(r,question='이중맹검에서 군 배정을 숨기는 이유는 무엇인가?',intent='how')
        self.assertEqual(validate_plan(dict(requirements=[why]),{'t':target})[0]['intent'],'why')
        with self.assertRaises(ValueError):validate_plan(dict(requirements=[dict(r,target='foreign')]),{'t':target})
    def test_coverage_span_is_chosen_from_actual_source_not_invented_design(self):
        target,r=self.fixture();r=validate_plan(dict(requirements=[r]),{'t':target})[0];job=dict(id='1',target=target,requirement=r)
        parts=target_parts(job);index=parts.index('placebo')
        value=resolve_parts(dict(reviews=[dict(id='1',target_part=index,target_span='a double-blind randomized trial')]),[job])
        self.assertEqual(value['reviews'][0]['target_span'],'placebo')
        for index in [True,-1,100]:self.assertEqual(resolve_parts(dict(reviews=[dict(id='1',target_part=index,target_span='invented')]),[job])['reviews'][0]['target_span'],'')
    def test_genomic_size_example_is_not_plasmid_topology_evidence(self):
        from evidence_scope import scope_issue
        from reading_editorial import apply
        row=dict(status='confirmed',anchor='cleaved the plasmid',source=dict(quote='Uncut genomic DNA is usually too large to run through the gel and forms a single large band at the top.'),explanation='절단되지 않은 DNA는 너무 커서 겔 상단에 하나의 큰 밴드를 형성한다.',bridge='이 패턴은 플라스미드 절단의 기준이다.',scope='different_scope')
        self.assertTrue(scope_issue(row))
        with tempfile.TemporaryDirectory() as tmp:self.assertEqual(apply(tmp,'background_gap_repair',[row])[0]['status'],'needs_review')
        valid=dict(row,scope='general_principle',explanation='DNA 조각은 크기에 따라 이동 속도가 달라진다.',bridge='크기 분리 원리만 배경으로 사용하며 플라스미드 위상별 이동은 미확인이다.')
        self.assertIsNone(scope_issue(valid))

    def test_specific_phrase_channel_beats_ambiguous_bias_topic(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'book.sqlite3';con=sqlite3.connect(db)
            con.execute('CREATE TABLE docs(id TEXT,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)');con.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,kind UNINDEXED,text,heading,tokenize='porter unicode61')")
            rows=[('specific','Signal detection explains how expectations affect distinguishing a stimulus from background noise in a perceptual decision.','Sensation and perception',10),('noise','Bias in social attitudes influences memory and judgment. Social bias and discrimination can affect social groups.','Social psychology',20)]
            for id,text,heading,page in rows:
                con.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)',(id,'body',text,heading,page,'{}'));con.execute('INSERT INTO search VALUES(?,?,?,?)',(id,'body',text,heading))
            con.commit();con.close();target,r=self.fixture();r.update(label='signal detection',terms=['signal detection','response criterion'])
            self.assertEqual(candidates(db,r,target)[0]['id'],'specific')

if __name__=='__main__':unittest.main()
