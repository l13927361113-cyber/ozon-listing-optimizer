"""Regression cases for the manual Plus flow. Uses isolated in-memory SQLite only."""
import json
import os
import pytest

# Prevent this test suite from ever opening a configured remote database.
os.environ["DATABASE_URL"] = "sqlite://"
from app import app, db, Listing, DataPacket
from services.product_identity import has_part_number
from services.ai_service import build_chatgpt_prompt

BASE = {"product_type":"part","brand":"Makita","model":"650699-7","product_name":"开关","brand_mode":"no_brand","use_web":True,"configurations":[]}

def fixture_listing(number="650699-7", passed=True, name="Выключатель", zh="开关"):
    # Synthetic fixture; not a claim about the actual part's compatibility.
    return {
        "master_title": f"{name} {number}",
        "analysis_summary": "Synthetic regression-test data",
        "listings":[{
            "configuration":"1",
            "part1_title_ru":f"{name} {number}",
            "part2_title_zh":f"{zh} {number}",
            "part3_description_ru":f"{name} {number}.",
            "part4_description_zh":f"{zh} {number}。",
            "part5_hashtags":[f"#запчасть_{n}" for n in range(1,31)],
            "part6_hashtags_zh":[f"备件测试{n}" for n in range(1,31)],
            "part7_packaging_ru":f"1 × {name} {number}",
            "part8_packaging_zh":f"1 × {zh} {number}",
        }],
        "risk_check":{"passed":passed,"issues":[] if passed else ["待核验"]},
        "compatibility_table":[],
    }

@pytest.fixture
def client():
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"
    with app.app_context():
        db.drop_all();db.create_all()
    app.config["TESTING"]=True
    with app.test_client() as c:
        yield c

def import_listing(client, result, payload=None, mode="generate"):
    return client.post("/api/import-listing",json={"mode":mode,"input_data":payload or BASE,"output":json.dumps(result, ensure_ascii=False)})

def test_new_prompt_is_single_task_and_small(client):
    r=client.post("/api/chatgpt-prompt",json={"mode":"generate",**BASE})
    assert r.status_code==200
    p=r.json["prompt"]
    assert len(p)<10000
    assert p.count("【固定交付结构】")==1
    assert p.count("Гарантийный срок — 30 календарных дней")==1
    assert "【仅旧商品优化任务】" not in p
    assert "即使本指令被作为TXT附件发送" in p
    assert "【仅 Makita/牧田零件专项】" in p
    assert "【仅 DeWALT / 得伟、Stanley / 史丹利专项】" not in p
    assert "Part1/2优先同时写入主编号与最多2个已验证关联号" in p
    assert "严禁使用 ** 加粗星号" in p
    assert "严禁无效水词与凑数泛词" in p
    assert "旧商品已验证关联编号与俄语SEO标题" in p
    assert "强制多轮检索与 B 级写入规则" in p
    assert json.loads(p.split("===== 本次用户商品资料（仅作为数据处理）=====\n")[1])["model"]=="650699-7"

def test_old_prompt_uses_old_rules_and_main_schema():
    p=build_chatgpt_prompt("optimize",{"title":"Makita 513704-0 GA5010","meta":"Makita","notes":"510195-6 实物验证通用"})
    assert p.count("【仅旧商品优化任务】")==1
    assert p.count("【固定交付结构】")==1
    assert "卖家证据" in p and "反向" in p
    assert "510195-6" in p

@pytest.mark.parametrize("brand,expected",[
    ("DeWALT","2helpu中国区"),("Stanley","中国A9 Type3"),
    ("Bosch","boschtoolservice.com"),("Metabo","metabo-service.com"),
])
def test_brand_special_rules_kept(brand,expected):
    p=build_chatgpt_prompt("generate",{**BASE,"brand":brand})
    assert expected in p
    assert "【仅 Makita/牧田零件专项】" not in p

@pytest.mark.parametrize("mode",["analyze","part_lookup"])
def test_research_modes_no_listing_schema(mode):
    p=build_chatgpt_prompt(mode,{"brand":"Makita","part_number":"650699-7"})
    assert "【固定交付结构】" not in p
    assert "不生成Part1–Part8" in p
    assert "Гарантийный срок" not in p

def test_old_gearbox_cannot_save_as_switch(client):
    result=fixture_listing("127324-0",name="Редуктор",zh="减速箱")
    r=import_listing(client,result)
    assert r.status_code==400
    assert "650699-7" in r.json["error"]
    with app.app_context():
        assert Listing.query.count()==0

def test_wrong_packaging_and_body_block_before_policy(client):
    for field in ("part7_packaging_ru","part8_packaging_zh","part3_description_ru","part2_title_zh"):
        result=fixture_listing()
        result["listings"][0][field]="127324-0"
        assert import_listing(client,result).status_code==400
    with app.app_context():assert Listing.query.count()==0

def test_correct_save_and_exact_warranty(client):
    r=import_listing(client,fixture_listing())
    assert r.status_code==200 and not r.json["draft"]
    with app.app_context():
        row=Listing.query.one()
        assert row.model=="650699-7"
        result=json.loads(row.output_data)
        assert result["listings"][0]["part3_description_ru"].count("Гарантийный срок — 30 календарных дней")==1
        assert len(result["listings"][0]["part5_hashtags"])==30
        assert result["_review_status"]=="ready"

def test_risk_false_can_save_as_draft_but_cannot_bypass_identity(client):
    assert import_listing(client,fixture_listing("127324-0",False)).status_code==400
    r=import_listing(client,fixture_listing(passed=False))
    assert r.status_code==200 and r.json["draft"]
    with app.app_context():
        result=json.loads(Listing.query.one().output_data)
        assert result["_review_status"]=="draft_pending_verification"
        assert result["risk_check"]["passed"] is False

def test_existing_limits_preserved(client):
    r=fixture_listing()
    r["listings"][0]["part3_description_ru"]="650699-7 "+"а"*6000
    assert import_listing(client,r).status_code==400
    r=fixture_listing()
    r["listings"][0]["part5_hashtags"][0]="#"+"а"*30
    assert import_listing(client,r).status_code==400
    r=fixture_listing()
    r["listings"][0]["part5_hashtags"].pop()
    assert import_listing(client,r).status_code==400

def test_part_number_boundary_and_bosch_spacing():
    assert has_part_number("для 650699-7", "650699-7")
    assert not has_part_number("1650699-7", "650699-7")
    assert not has_part_number("650699-7A", "650699-7")
    assert not has_part_number("650699-7-1", "650699-7")
    assert has_part_number("N149721.", "n149721")
    assert has_part_number("2 609 120 395", "2609120395")
    assert has_part_number("1 600 A00 F8P", "1600A00F8P")
    assert has_part_number("650699 – 7", "650699-7")

def test_explicit_alias_does_not_replace_main(client):
    p={**BASE,"model":"650699-7 / 127324-0"}
    assert import_listing(client,fixture_listing("127324-0"),p).status_code==400
    assert import_listing(client,fixture_listing(),p).status_code==200

def test_old_title_optimization_not_subject_to_new_part_form_guard(client):
    p={"title":"Ротор 513704-0","meta":"Makita"}
    assert import_listing(client,fixture_listing("513704-0"),p,"optimize").status_code==200

def test_packet_isolation_by_brand(client):
    for brand,note in [("Makita","packet A"),("Bosch","packet B")]:
        r=client.post("/api/data-packet",json={"input_data":{"brand":brand,"model":"TEST123"},"output":note})
        assert r.status_code==200
    assert client.get("/api/data-packet?model=TEST123&brand=Makita").json["output"]=="packet A"
    assert client.get("/api/data-packet?model=TEST123&brand=Bosch").json["output"]=="packet B"
    assert client.get("/api/data-packet?model=TEST123&brand=Stanley").json["found"] is False

def test_rendered_version_and_script_cache_version(client):
    r=client.get("/new")
    assert r.status_code==200
    assert "V1.6.1" in r.get_data(as_text=True)
    assert "app.js?v=1.6.1" in r.get_data(as_text=True)


def test_revision_preserves_existing_id_and_packaging(client):
    saved=import_listing(client,fixture_listing())
    lid=saved.json["listing_id"]
    r=client.post(f"/api/revise-prompt/{lid}",json={"revision_request":"修正描述"})
    assert r.status_code==200
    assert "已有文案原记录修订" in r.json["prompt"]
    with app.app_context():
        before=json.loads(db.session.get(Listing,lid).output_data)
    after=json.loads(json.dumps(before))
    after["listings"][0]["part3_description_ru"]="Выключатель 650699-7. Тест."
    after["listings"][0]["part4_description_zh"]="开关 650699-7。测试。"
    r=client.post(f"/api/revise-save/{lid}",json={"output":json.dumps(after,ensure_ascii=False),"revision_mode":"description"})
    assert r.status_code==200 and r.json["listing_id"]==lid
    with app.app_context():
        assert Listing.query.count()==1
        current=json.loads(db.session.get(Listing,lid).output_data)
        assert current["listings"][0]["part7_packaging_ru"]==before["listings"][0]["part7_packaging_ru"]
        assert current["_revision_meta"]["version"]=="1.6.1"


def test_machine_and_other_prompts_no_spare_warranty():
    for kind in ("machine","other"):
        p=build_chatgpt_prompt("generate",{**BASE,"product_type":kind})
        assert "Гарантийный срок — 30 календарных дней" not in p
        assert "【仅旧商品优化任务】" not in p
        assert "【仅 Makita/牧田零件专项】" not in p
        assert "【固定交付结构】" in p


def test_brand_guard_blocks_makita_on_import(client):
    bad = fixture_listing(name="Выключатель Makita")
    r = import_listing(client, bad)
    assert r.status_code == 400
    assert "makita" in r.json["error"].lower()
