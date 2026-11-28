"""INSEE commune passage: codes ANFR uses that are not current communes."""

from radioref_qod.seeds.insee import build_passage

COMMUNES = """\
"TYPECOM","COM","REG","DEP","CTCD","ARR","TNCC","NCC","NCCENR","LIBELLE","CAN","COMPARENT"
"COM","75056","11","75","75C","751","0","PARIS","Paris","Paris","7599",""
"ARM","75116","11","75","75C","751","0","PARIS 16","Paris 16e","Paris 16e Arrondissement","","75056"
"COM","49126","52","49","49D","492","0","CHEMILLE EN ANJOU","Chemillé-en-Anjou","Chemillé-en-Anjou","4905",""
"COMD","49069","52","49","49D","492","0","CHEMILLE","Chemillé","Chemillé","","49126"
"COM","93066","11","93","93D","932","0","SAINT DENIS","Saint-Denis","Saint-Denis","9399",""
"""

# Pierrefitte (93059) merged into Saint-Denis via an intermediate code, to test chains.
MOVES = """\
"MOD","DATE_EFF","TYPECOM_AV","COM_AV","TNCC_AV","NCC_AV","NCCENR_AV","LIBELLE_AV","TYPECOM_AP","COM_AP","TNCC_AP","NCC_AP","NCCENR_AP","LIBELLE_AP"
"32","2020-01-01","COM","93059","0","PIERREFITTE","Pierrefitte","Pierrefitte","COM","93999","0","X","X","X"
"32","2025-01-01","COM","93999","0","X","X","X","COM","93066","0","SAINT DENIS","Saint-Denis","Saint-Denis"
"20","2024-01-01","COM","","0","","","","COM","97617","0","Y","Y","Y"
"""


def test_passage_maps_arrondissements_delegated_and_merged_communes():
    rows = {r["old_code"]: (r["com_code"], r["kind"]) for r in build_passage(COMMUNES, MOVES)}
    assert rows["75116"] == ("75056", "ARM")
    assert rows["49069"] == ("49126", "COMD")
    assert rows["93059"] == ("93066", "mvt")          # followed through 93999
    assert "" not in rows                             # creations have no old code
    assert "75056" not in rows                        # current communes are not remapped
