# iw-gender-comparisons-odyssey

This is the github repository containing the code and results for "Comparing Gendered Characteristics Across Translations of Homer’s Odyssey," which describes implementation specifics and analyzes the results. 

Repository Overview:

pipeline:
    This folder contains the scripts used for adjective comparisons. The comments at the beginning of each file has more in depth comments, but here is a general overview:

    align_text.py : outputs book{N}_sections.jsonl and book{N}_links.tsv to --outdir,   
                    aligns Butler's and Murray's xml files with UGARIT grc-alignment

    diagnose_align.py : takes in align_out and outputs alignment diagnostics

    build_adj_table.py : outputs adj_instances.csv, joins treebank data with alignment data

    list_targets.py : outputs targets_to_label.xlsx, reads from adj_instances.csv for hand 
                      labeling

    apply_labels.py : outputs adj_labeled.csv, applies the labels from 
                      targets_to_label.xlsx and adj_inatsnces.csv
                    
    tag_epithets.py : outputs adj_tagged.csv and epithet_pairs.csv, reads adj_labeled.csv

    compare_groups.py : outputs group_rows.csv, reads adj_labeled.csv and diag_out/
                        lemmatized
        
    make_checklist.py : outputs checklist.xlsx for hand checking adjective alignment
                        reads group_rows.csv
    
    bridge_align.py : outputs alignment data (align_out) for Pope, Cowper, and Bryant using 
                      murray/align_out as bridge

    make_translator_checklist.py : outputs checklist.xlsx for Pope, Cowper, and Bryant from 
                                   alignment data

    make_spotcheck.py : outputs spotcheck.xlsx, pulls random entries for hand checking

analysis :
    Used for adjective analysis work (variety, spread, entropy, etc)

    flat_table.py : writes flat_table.csv from each translator's checklist.xlsx 

    all_words.py : writes all_words.xlsx to compare all five translators

    keep_both.py : writes keep_both.xlsx for a pair of translators

    cache_vectors.py : writes word_vectors.py from flat_table.csv and the fastText model

    embed_spread.py : generates spread/entropy data from word_vectors.py and flat_table.py

    side_by_side.py : writes side_by_side.xlsx and adjective_consistency.csv

    variety_agreement.py : writes variety.csv and agreement.csv

    variety_agreement_report.py : generates variety data from variety.csv and agreement.csv

vectorize : 
    Used for book-level embeddings

    embed_books.py : reads texts and applies embeddings

    prepare_texts.py : generates clean texts for booknlp

greek : 
    contains og greek texts and treebank

butler, murray, cowper, bryant, and pope : 
    contains align_out/diag_out (murray and butler) and adjective checklist + translation text (all)

agency :
    Used for BookNLP and verb agency work
    
    run_booknlp.py : outputs booknlp_out; runs booknlp on cleaned text

    character_profiles.py : outputs verbs.csv, char_adjectives.csv, agency_summary.csv, 
                            verbs_check.csv from booknlp data
    
    agency_report.py : writes agency.png and agency.xlsx from agency_summary_named.csv,   
                       agency_summary.csv, and verbs_check_marked.csv    

shared : 
    contains outputs from pipeline reused for all five translators

results :
    contains results from analysis

Requirements: 
    Python 3 with lxml, simalign, transformers, torch, numpy, matplotlib, openpyxl
    booknlp
    gensim
    cc.en.300.bin fastText model

See the main paper for references and acknowledgments.
