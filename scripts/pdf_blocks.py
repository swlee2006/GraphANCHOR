"""Generic source-bound PDF block extraction shared by analysis and views."""
def extract_blocks(pdf):
    import fitz
    from retrieve_textbook_scope import clean_text, column_first_key, outline_paths
    result, blank = [], []
    with fitz.open(pdf) as doc:
        paths = outline_paths(doc)
        for index,page in enumerate(doc):
            blocks = [(i,b) for i,b in enumerate(page.get_text("blocks")) if b[6] == 0]
            if not page.get_text().strip(): blank.append(index+1)
            for bid,block in sorted(blocks,key=lambda pair:column_first_key(pair[1],page.rect.width)):
                text = clean_text(block[4])
                if sum(ch.isalpha() for ch in text) < 8: continue
                result.append(dict(unit_id=f"pdf_p{index+1:05d}_b{bid:04d}",page_1_based=index+1,
                                   block_ids=[bid],toc_path=paths[index+1],text=text))
    if not result:
        raise ValueError("No extractable text in PDF. OCR/scanned PDFs are not supported: "+str(pdf))
    return result, blank
