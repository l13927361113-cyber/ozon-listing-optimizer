import os, json, uuid, base64, re
from datetime import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for
from dotenv import load_dotenv
from database.models import db, Listing, DataPacket
from services.ai_service import analyze_product, generate_listing, optimize_listing, lookup_part, build_chatgpt_prompt, one_click_listing, listing_rules
from services.import_utils import parse_chatgpt_json, normalize_tags, invalid_tag_reason
from services.listing_rules import apply_policy, validate_tags, validate_description_lengths, validate_risk_check
from services.product_identity import validate_product_identity

load_dotenv()
APP_VERSION = "1.6.1"
app = Flask(__name__)

@app.context_processor
def inject_app_version():
    return {"app_version": APP_VERSION}
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///ozon_listing.db").replace("postgres://","postgresql://")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db.init_app(app)

with app.app_context():
    db.create_all()

@app.get("/")
def index():
    recent = Listing.query.order_by(Listing.created_at.desc()).limit(10).all()
    return render_template("index.html", recent=recent)

@app.get("/new")
def new_product():
    return render_template("new_product.html")

@app.post("/api/analyze")
def api_analyze():
    data = request.get_json(force=True)
    try:
        result = analyze_product(data)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.post("/api/generate")
def api_generate():
    data = request.get_json(force=True)
    try:
        result = generate_listing(data)
        apply_policy(result, data)
        validate_description_lengths(result)
        record = Listing(
            title=result.get("master_title") or data.get("model") or data.get("product_name") or "未命名商品",
            product_type=data.get("product_type",""),
            brand=data.get("brand",""),
            model=data.get("model",""),
            input_data=json.dumps(data, ensure_ascii=False),
            output_data=json.dumps(result, ensure_ascii=False),
        )
        db.session.add(record); db.session.commit()
        result["listing_id"] = record.id
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.post("/api/one-click")
def api_one_click():
    data=request.get_json(silent=True) or {}
    old=data.get("mode")=="optimize"
    if old and not str(data.get("title") or "").strip():
        return jsonify({"error":"请输入旧商品标题"}),400
    if not old and not any(str(data.get(k) or "").strip() for k in ("model","product_name","info")):
        return jsonify({"error":"请输入商品型号、名称或资料"}),400
    try:
        result=one_click_listing(data,old=old)
        record=Listing(title=str(result.get("master_title") or data.get("title") or data.get("product_name") or data.get("model") or "未命名商品")[:500],
            product_type="旧商品优化" if old else str(data.get("product_type") or ""),
            brand=str(data.get("brand") or "")[:200],model=str(data.get("model") or result.get("fact_packet",{}).get("part_number") or "")[:200],
            input_data=json.dumps(data,ensure_ascii=False),output_data=json.dumps(result,ensure_ascii=False))
        db.session.add(record);db.session.commit()
        return jsonify({"listing_id":record.id,"version":APP_VERSION})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error":str(e)}),422

@app.get("/optimize")
def optimize_page():
    return render_template("optimize.html")

@app.post("/api/optimize")
def api_optimize():
    data=request.get_json(force=True)
    try:
        result=optimize_listing(data)
        record=Listing(
            title=result.get("title") or "旧商品优化",
            product_type="旧商品优化",
            brand=data.get("brand",""),
            model=data.get("model",""),
            input_data=json.dumps(data, ensure_ascii=False),
            output_data=json.dumps(result, ensure_ascii=False),
        )
        db.session.add(record); db.session.commit()
        result["listing_id"]=record.id
        return jsonify(result)
    except Exception as e:
        return jsonify({"error":str(e)}),500

@app.get("/revise")
def revise_page():
    rows=Listing.query.order_by(Listing.id.desc()).all()
    return render_template("revise.html", listings=rows)

@app.post("/api/revise-prompt/<int:listing_id>")
def revise_prompt(listing_id):
    row=Listing.query.get_or_404(listing_id)
    data=request.get_json(silent=True) or {}
    original=json.loads(row.output_data or '{}')
    inp=json.loads(row.input_data or '{}')
    if not isinstance(original,dict) or not original.get('listings'):
        return jsonify({'error':'该记录没有完整 Part0–Part8 JSON，无法直接修订'}),400
    sections=data.get('sections') or ['part3_description_ru','part4_description_zh']
    allowed={'part1_title_ru','part2_title_zh','part3_description_ru','part4_description_zh','part5_hashtags','part6_hashtags_zh','part7_packaging_ru','part8_packaging_zh'}
    if not isinstance(sections,list) or not sections or any(x not in allowed for x in sections):
        return jsonify({'error':'修正范围无效'}),400
    # Seller-supplied evidence is added to the manual ChatGPT prompt, not searched by Render.
    revision_request=str(data.get('revision_request') or '').strip()
    evidence_notes=str(data.get('evidence_notes') or '').strip()
    reference_links=str(data.get('reference_links') or '').strip()
    corrected_part_number=str(data.get('part_number') or '').strip()
    if corrected_part_number and corrected_part_number != str(inp.get('part_number') or row.model or '').strip():
        sections=list(dict.fromkeys(sections+['part1_title_ru','part2_title_zh','part3_description_ru','part4_description_zh','part5_hashtags','part6_hashtags_zh','part7_packaging_ru','part8_packaging_zh']))
    if any(len(x)>12000 for x in (revision_request,evidence_notes,reference_links,corrected_part_number)):
        return jsonify({'error':'单项补充资料不能超过12000字符'}),400
    if not revision_request:
        return jsonify({'error':'请先填写本次需要修正的具体要求'}),400
    evidence_block=('\n===== 本次卖家修正要求（优先执行）=====\n'+revision_request+
        '\n===== 新增卖家核验资料 / 商家资料（须区分证据来源）=====\n'+(evidence_notes or '无')+
        '\n===== 参考链接（请在 ChatGPT 中联网核验）=====\n'+(reference_links or '无')+
        '\n===== 截图操作提示 =====\n如果用户提供了商品截图、零件标签或爆炸图，请结合用户在 ChatGPT 当前对话中上传的图片进行分析；网站不会自动传输本地图片给 ChatGPT。\n'
        '\n【联网核验工作流】由 ChatGPT 主动搜索官方零件目录及可信维修资料；Render 不负责联网检索。保留卖家已验证型号，除非查到明确矛盾；扩展未列出的适配机器；调查相近零件号是否属于替代件，不能因同电压/同机型就认定可互换。对新增型号和替代关系在 Part0、compatibility_table 和 risk_check 标注实际证据及链接；不能伪造官方核验。\n'
        '【得伟 DeWALT / 史丹利 Stanley 专项规则】以中国市场机器型号及Type为首要核验入口，再交叉比对俄罗斯/欧美市场型号。地区型号名称不同但制造商目录确认使用相同零件号时，应归入同一适配组；同型号不同Type或不同地区若零件号不同，必须分开。不同零件号只有在制造商资料明确替代/互换或多份可靠维修目录明确支持时才可判定替代；不得仅凭外观、电压或商家标题认定通用。商家资料是线索，不等同制造商确认。主动寻找用户未列出的适配型号，并标注中国/俄罗斯/欧美市场、Type及证据。\n'
        + (('【用户手动确认/修正的零件号】本次正确零件号为：'+corrected_part_number+'。请将其作为本次核验主编号，同时检查原记录编号是否误填、是否存在替代号；不要把机器型号误当零件号。\n') if corrected_part_number else ''))
    instruction=listing_rules('optimize' if inp.get('title') or inp.get('mode')=='optimize' else 'generate',inp)
    prompt=('【已有文案原记录修订，不是新商品生成】\n'
            '保留原记录ID及全部已核验零件号、型号、品牌策略、地区/Type限制。仅修订指定字段：'+', '.join(sections)+'。\n'
            '未指定的 Part1–Part8 字段必须原样保留；如本次更正了实际销售零件号，则所有包含旧编号的标题、描述、标签、包装清单须同步更正，其他内容保持；若发现新的适配关系，允许同步更新 Part0、compatibility_table 和 risk_check（必须有证据）。如果修订Part3，必须同时修订Part4以保持准确翻译。\n'
            '【必须执行的修订动作：完全替换旧适配段落，不是仅添加新段落】\n'
            '在每个part3_description_ru中，找出旧的“Совместимость/适配型号”段落及其紧随的逐型号来源解释、卖家验证解释、笼统版本免责声明，整体删除并替换为以下结构：\n'
            'Совместимость\n'
            'Двигатель <零件号> подходит для следующих моделей:\n'
            'Серия <系列A>: <逐个确认的机型>.\n'
            'Серия <系列B>: <逐个确认的机型>.\n'
            '<按实际证据填写核验总结>\n'
            '上述“Двигатель”仅适用于电机；转子/定子/减速箱应替换为准确俄语零件名称。不得原样照抄占位符。\n'
            '禁止在新适配段落后残留旧句：例如“某型号来自卖家验证”“其他型号来自维修目录”“列入清单不代表所有版本都适配”“如果旧电机编号不同请核对”等泛泛解释。\n'
            '若有真实且影响购买的地区/Type/电压限制，必须在对应型号组中简明保留；不能一律删除具体限制。\n'
            '适配段落末尾按实际核验证据使用最新生成规则中的简短总结；确有交叉证据时原文保留固定总结，无证据不得假称已交叉核验。Part0及兼容表如实记录。\n'
            'part4_description_zh必须同步整体替换对应中文适配段落，保持相同分组与机型，不残留旧核验解释。\n'
            '核验详细证据、来源级别、冲突解释应在Part0/兼容表；如本次修订发现新增机型，应同步更新这些内部字段。\n'
            '【修订完成自检】新旧适配段落不可同时存在；Part3/4每个机型只在适配段出现一次；检查旧冗余句已被删除。\n'
            '零件Part3必须包含30自然日保修及固定七项排除、简短安装建议；最终Part3最多6000字符。标签恰好30个，每个最多30字符，编号格式遵守既有规则。\n'
            '仅返回一个完整可解析的JSON对象，不要省略任何原有字段。\n\n'
            +evidence_block+'\n===== 原文案JSON（修改指定字段，其他保持不变）=====\n'+json.dumps(original,ensure_ascii=False,indent=2)+'\n\n===== 原商品输入资料=====\n'
             +json.dumps(inp,ensure_ascii=False,indent=2)+'\n\n===== 最新生成规则（仅应用于本次指定修订字段）=====\n'+instruction+'\n\n立即按本次修订范围交付唯一完整JSON；未指定字段原样保留。')
    return jsonify({'prompt':prompt,'listing_id':row.id})

@app.post("/api/revise-save/<int:listing_id>")
def revise_save(listing_id):
    row=Listing.query.get_or_404(listing_id)
    data=request.get_json(silent=True) or {}
    output=str(data.get('output') or '').strip()
    if not output or len(output)>200000:return jsonify({'error':'请粘贴完整JSON（最多20万字符）'}),400
    try: parsed=parse_chatgpt_json(output)
    except ValueError as exc:return jsonify({'error':str(exc)}),400
    if not isinstance(parsed,dict) or not isinstance(parsed.get('listings'),list) or not parsed['listings']:
        return jsonify({'error':'必须包含完整listings数组'}),400
    inp=json.loads(row.input_data or '{}')
    old=json.loads(row.output_data or '{}')
    corrected_part_number=str(data.get('part_number') or '').strip()
    part_changed=bool(corrected_part_number and corrected_part_number != str(inp.get('part_number') or row.model or '').strip())
    if corrected_part_number:
        inp['part_number']=corrected_part_number
        row.model=corrected_part_number[:200]
    mode=data.get('revision_mode','description')
    if part_changed and mode == 'description':
        return jsonify({'error':'已修改零件号，请选择“重新优化标题、描述、标签”，确保所有文案编号一致'}),400
    if mode not in ('description','all'):
        return jsonify({'error':'修订模式无效'}),400
    if len(parsed['listings']) != len(old.get('listings',[])):
        return jsonify({'error':'配置数量不得改变，请在原记录内修订'}),400
    for i,(before,after) in enumerate(zip(old.get('listings',[]),parsed['listings']),1):
        for key in ('part7_packaging_ru','part8_packaging_zh'):
            if not part_changed and after.get(key)!=before.get(key):
                return jsonify({'error':f'第{i}个配置的Part7/8不得修改'}),400
        if mode=='description':
            for key in ('part1_title_ru','part2_title_zh','part5_hashtags','part6_hashtags_zh'):
                if after.get(key)!=before.get(key):
                    return jsonify({'error':f'只修正Part3/4时，{key}必须保持原样'}),400
    required=('part1_title_ru','part2_title_zh','part3_description_ru','part4_description_zh','part5_hashtags','part6_hashtags_zh','part7_packaging_ru','part8_packaging_zh')
    for idx,item in enumerate(parsed['listings'],1):
        if not isinstance(item,dict) or any(not item.get(k) for k in required):return jsonify({'error':f'第{idx}个配置缺少Part1–Part8字段'}),400
        if not isinstance(item['part5_hashtags'],list) or len(item['part5_hashtags'])!=30:return jsonify({'error':f'第{idx}个配置的标签不是30个'}),400
        item['part5_hashtags']=normalize_tags(item['part5_hashtags'],inp.get('part_number') or inp.get('model') or '',inp.get('brand') or '')
        for j,tag in enumerate(item['part5_hashtags'],1):
            reason=invalid_tag_reason(tag)
            if reason:return jsonify({'error':f'第{idx}个配置第{j}个标签{tag}：{reason}'}),400
    try:
        if corrected_part_number:
            validate_product_identity(parsed, inp, "optimize")
        validate_tags(parsed,inp)
        apply_policy(parsed,inp)
        validate_description_lengths(parsed)
    except ValueError as exc:return jsonify({'error':str(exc)}),400
    parsed["_review_status"] = "ready" if isinstance(parsed.get("risk_check"),dict) and parsed["risk_check"].get("passed") is True else "draft_pending_verification"
    # Do not report success if the user pasted the unchanged original JSON.
    changed_fields=[]
    for i,(before,after) in enumerate(zip(old['listings'],parsed['listings']),1):
        for field in ('part1_title_ru','part2_title_zh','part3_description_ru','part4_description_zh','part5_hashtags','part6_hashtags_zh','part7_packaging_ru','part8_packaging_zh'):
            if before.get(field)!=after.get(field):
                changed_fields.append(f'配置{i} {field}')
    if parsed.get('compatibility_table')!=old.get('compatibility_table'): changed_fields.append('compatibility_table')
    if parsed.get('analysis_summary')!=old.get('analysis_summary'): changed_fields.append('analysis_summary')
    if parsed.get('risk_check')!=old.get('risk_check'): changed_fields.append('risk_check')
    if part_changed: changed_fields.append('part_number')
    if not changed_fields:
        return jsonify({'error':'修订内容与原记录相同，没有任何文案变化；请先将ChatGPT生成的新JSON粘贴到第3步，再保存。'}),400
    from datetime import datetime as _dt
    previous_meta=old.get('_revision_meta') or {}
    parsed['_revision_meta']={
        'revision_count':int(previous_meta.get('revision_count') or 0)+1,
        'revised_at':_dt.utcnow().isoformat(timespec='seconds')+'Z',
        'version':APP_VERSION,
        'changed_fields':changed_fields
    }
    # Important: preserve the stable database primary key; no new Listing row.
    row.output_data=json.dumps(parsed,ensure_ascii=False)
    if corrected_part_number: row.input_data=json.dumps(inp,ensure_ascii=False)
    row.title=str(parsed.get('master_title') or row.title)[:500]
    db.session.commit()
    return jsonify({'listing_id':row.id,'message':'修订成功，原记录已更新，编号未改变','redirect_url':f'/workspace?listing={row.id}'})

@app.post("/api/listings/<int:listing_id>/part-number")
def save_part_number(listing_id):
    """Edit metadata only. Do not silently rewrite customer-facing claims."""
    row=Listing.query.get_or_404(listing_id)
    data=request.get_json(silent=True) or {}
    number=str(data.get('part_number') or '').strip().upper()
    if not re.fullmatch(r'[A-Z0-9]{1,16}(?:-[A-Z0-9]{1,8})?(?:\s*/\s*[A-Z0-9]{1,16}(?:-[A-Z0-9]{1,8})?)*',number):
        return jsonify({'error':'零件号格式不正确；支持 N393970、1607000D7K、629851-8，以及多个编号用 / 分隔'}),400
    inp=json.loads(row.input_data or '{}')
    if not isinstance(inp,dict): inp={}
    inp['part_number']=number
    row.input_data=json.dumps(inp,ensure_ascii=False)
    row.model=number[:200]
    db.session.commit()
    return jsonify({'message':'档案零件号已保存；原文案未自动替换，请使用文案修正功能同步核验。','part_number':number,'listing_id':row.id})

@app.get("/parts")
def parts():
    return render_template("part_lookup.html")

@app.post("/api/part-lookup")
def api_part_lookup():
    data=request.get_json(force=True)
    try:
        return jsonify(lookup_part(data.get("part_number",""), data))
    except Exception as e:
        return jsonify({"error":str(e)}),500


@app.post("/api/chatgpt-prompt")
def chatgpt_prompt():
    data=request.get_json(force=True) or {}
    mode=data.get("mode", "analyze")
    if mode not in ("analyze", "generate", "optimize", "part_lookup"):
        return jsonify({"error":"不支持的模式"}),400
    return jsonify({"prompt":build_chatgpt_prompt(mode,data)})

@app.post("/api/import-listing")
def import_listing():
    data=request.get_json(force=True) or {}
    output=(data.get("output") or "").strip()
    if not output:
        return jsonify({"error":"请先粘贴 ChatGPT 结果"}),400
    if len(output)>200000:
        return jsonify({"error":"内容过长"}),400
    inp=data.get("input_data") or {}
    if not isinstance(inp,dict):
        return jsonify({"error":"商品数据格式错误"}),400
    mode=data.get("mode") or "generate"
    parsed=None
    if mode in ("generate", "optimize"):
        try:
            parsed=parse_chatgpt_json(output)
        except ValueError as exc:
            return jsonify({"error":str(exc)}),400
        if not isinstance(parsed,dict) or not isinstance(parsed.get("listings"),list) or not parsed["listings"]:
            return jsonify({"error":"缺少完整 listings 数组，请让 ChatGPT 按 Part0–Part8 JSON 模板重新输出"}),400
        required=("part1_title_ru","part2_title_zh","part3_description_ru","part4_description_zh","part5_hashtags","part6_hashtags_zh","part7_packaging_ru","part8_packaging_zh")
        for index,entry in enumerate(parsed["listings"],1):
            if not isinstance(entry,dict) or any(not entry.get(k) for k in required):
                return jsonify({"error":f"第 {index} 个配置缺少 Part1–Part8 字段"}),400
            if not isinstance(entry["part5_hashtags"],list) or len(entry["part5_hashtags"])!=30:
                return jsonify({"error":f"第 {index} 个配置的俄文标签不是30个"}),400
            entry["part5_hashtags"]=normalize_tags(entry["part5_hashtags"], inp.get("part_number") or inp.get("model") or "", inp.get("brand") or "")
            for tag_index, tag in enumerate(entry["part5_hashtags"], 1):
                reason = invalid_tag_reason(tag)
                if reason:
                    return jsonify({"error":f"第 {index} 个配置的第 {tag_index} 个标签 {tag}：{reason}"}),400
        try:
            validate_product_identity(parsed, inp, mode)
            validate_tags(parsed, inp)
            apply_policy(parsed, inp)
            validate_description_lengths(parsed)
        except ValueError as exc:
            return jsonify({"error":str(exc)}),400
        parsed["_review_status"] = "ready" if isinstance(parsed.get("risk_check"),dict) and parsed["risk_check"].get("passed") is True else "draft_pending_verification"
        parsed.setdefault("compatibility_table",[])
        parsed.setdefault("analysis_summary","待核验：请查看文案中的事实来源")
    title=(parsed or {}).get("master_title") or inp.get("title") or inp.get("product_name") or inp.get("model") or inp.get("part_number") or "ChatGPT导入文案"
    row=Listing(title=str(title)[:500],product_type=str(inp.get("product_type") or mode)[:100],
                brand=str(inp.get("brand") or "")[:200],model=str(inp.get("model") or inp.get("part_number") or "")[:200],
                input_data=json.dumps(inp,ensure_ascii=False),output_data=json.dumps(parsed if parsed is not None else {"raw_output":output,"source":"ChatGPT Plus 手动导入"},ensure_ascii=False))
    db.session.add(row);db.session.commit()
    is_draft = bool(parsed is not None and not (isinstance(parsed.get("risk_check"),dict) and parsed["risk_check"].get("passed") is True))
    return jsonify({"listing_id":row.id,"draft":is_draft,"message":"已保存为待核验草稿，不可发布" if is_draft else "已保存到文案库"})

def _packet_brand(value):
    brand = str(value or "").strip().casefold()
    aliases = {"牧田":"makita", "макита":"makita", "博世":"bosch", "бош":"bosch",
               "得伟":"dewalt", "史丹利":"stanley", "麦太保":"metabo"}
    return aliases.get(brand, brand)


def _matching_packet(model, brand=None):
    query = DataPacket.query.filter_by(model=model).order_by(DataPacket.id.desc())
    if brand is None:
        return query.first()
    for packet in query.all():
        try:
            inp = json.loads(packet.input_data or "{}")
            if isinstance(inp, dict) and _packet_brand(inp.get("brand")) == _packet_brand(brand):
                return packet
        except (ValueError, TypeError):
            continue
    return None


@app.post("/api/data-packet")
def save_data_packet():
    data=request.get_json(silent=True) or {}
    inp=data.get("input_data") or {}
    output=(data.get("output") or "").strip()
    if not isinstance(inp,dict) or not output or len(output)>200000:
        return jsonify({"error":"请填写商品信息并粘贴完整 Data Packet（不超过20万字）"}),400
    model=str(inp.get("model") or inp.get("part_number") or "").strip()
    if not model:return jsonify({"error":"请先填写型号或零件号"}),400
    row=_matching_packet(model, inp.get("brand",""))
    if row is None:
        row=DataPacket(model=model)
        db.session.add(row)
    row.product_name=str(inp.get("product_name") or "")[:500]
    row.input_data=json.dumps(inp,ensure_ascii=False)
    row.packet_text=output
    row.updated_at=datetime.utcnow()
    db.session.commit()
    return jsonify({"id":row.id,"message":"Data Packet 已保存"})

@app.get("/api/data-packet")
def read_data_packet():
    model=(request.args.get("model") or "").strip()
    if not model:return jsonify({"error":"缺少零件号"}),400
    row=_matching_packet(model, request.args.get("brand"))
    if not row:return jsonify({"found":False})
    return jsonify({"found":True,"id":row.id,"output":row.packet_text,"updated_at":row.updated_at.isoformat()})

@app.get('/api/revision-status')
def revision_status():
    rows=Listing.query.order_by(Listing.id.desc()).all()
    result={}
    for row in rows:
        try:
            meta=json.loads(row.output_data or '{}').get('_revision_meta')
            if meta:result[str(row.id)]=meta
        except (ValueError,TypeError,AttributeError):pass
    return jsonify(result)

@app.get("/workspace")
def workspace():
    rows=Listing.query.order_by(Listing.id.desc()).all()
    return render_template("workspace.html", listings=rows)

@app.delete("/api/listings/<int:listing_id>")
def delete_listing(listing_id):
    row=Listing.query.get_or_404(listing_id)
    db.session.delete(row)
    db.session.commit()
    return jsonify({"deleted":True,"id":listing_id})

@app.get("/api/listings/<int:listing_id>")
def get_listing(listing_id):
    row=Listing.query.get_or_404(listing_id)
    return jsonify({
        "id":row.id, "title":row.title, "product_type":row.product_type,
        "brand":row.brand, "model":row.model,
        "input_data":json.loads(row.input_data or "{}"),
        "output_data":json.loads(row.output_data or "{}"),
        "created_at":row.created_at.isoformat()
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000)), debug=os.getenv("FLASK_DEBUG","0")=="1")
