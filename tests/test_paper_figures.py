from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from paper_figures import callouts,inventory,attach

class FigureTests(unittest.TestCase):
    def test_panel_callouts_map_to_figures_and_supplements_stay_distinct(self):
        self.assertEqual(callouts('The variants were tested (Figs. 1A and 2A and figs. S3A and S8A).'),['figure_1','figure_2','figure_S3','figure_S8'])
        self.assertEqual(callouts('See Table 2 and Figure 3B.'),['table_2','figure_3'])
        self.assertEqual(callouts('Metabolites increased (Supplementary Fig. 2).'),['figure_S2'])

    def test_caption_is_a_source_locator_not_an_invented_image_interpretation(self):
        structure=dict(paragraphs=[dict(section_role='caption',text='Fig. 2. Mutants were compared with wild type.',unit_id='b',page_1_based=3),dict(section_role='caption',text='(A) A caption continuation.',unit_id='c',page_1_based=3)])
        figures=inventory(structure,'pdf-hash');self.assertEqual(len(figures),1)
        self.assertEqual(figures[0]['source']['quote'],structure['paragraphs'][0]['text'])
        self.assertEqual(figures[0]['source']['pdf_page'],3)
        units=[dict(id='t',quote='A new enzyme cleaves DNA.',supporting_sentences=[dict(source=dict(quote='The mutations changed cleavage (Fig. 2A and fig. S1).'))])]
        value=attach(figures,units);self.assertEqual(value[0]['knowledge_ids'],['t'])
        self.assertEqual(units[0]['figures'][0]['id'],'figure_2');self.assertEqual(units[0]['unavailable_figure_references'],['figure_S1'])
        self.assertNotIn('novelty',figures[0])

if __name__=='__main__':unittest.main()
