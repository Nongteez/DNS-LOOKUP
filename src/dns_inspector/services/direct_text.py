"""Wording of the customer reports in English and Thai.

Each entry is `(English, Thai)`. Values from the inspection, such as names, addresses, status
texts and remarks, are never translated.
"""

from __future__ import annotations

from dns_inspector.models.direct_access import (
    Assessment,
    Combined,
    Remediation,
    RouteStatus,
    TechnicalResult,
    TlsState,
)

LANGUAGES = {"en": "English", "th": "ไทย (Thai)"}
A, C, R = Assessment, Combined, TechnicalResult

LABELS: dict[object, tuple[str, str]] = {
    A.CONFIRMED: (A.CONFIRMED.label, "ยืนยันว่าเข้าถึงโดยตรงได้"),
    A.UNREACHABLE: (A.UNREACHABLE.label, "เข้าถึงโดยตรงไม่ได้"),
    A.OBSERVED: (A.OBSERVED.label, "พบการตอบกลับ HTTP"),
    A.REVIEW: (A.REVIEW.label, "ต้องตรวจสอบเพิ่มเติม"),
    A.INCONCLUSIVE: (A.INCONCLUSIVE.label, "ยังสรุปไม่ได้"),
    A.NOT_TESTED: (A.NOT_TESTED.label, "ไม่ได้ทดสอบ"),
    R.HTTP_RESPONSE: (R.HTTP_RESPONSE.label, "ได้รับการตอบกลับ HTTP"),
    R.TIMEOUT: (R.TIMEOUT.label, "หมดเวลาเชื่อมต่อ"),
    R.REFUSED: (R.REFUSED.label, "ถูกปฏิเสธการเชื่อมต่อ"),
    R.TLS_FAILED: (R.TLS_FAILED.label, "ตรวจสอบ TLS ไม่ผ่าน"),
    R.DNS_FAILED: (R.DNS_FAILED.label, "DNS ล้มเหลว"),
    R.NETWORK_ERROR: (R.NETWORK_ERROR.label, "ข้อผิดพลาดของเครือข่าย"),
    R.UNEXPECTED_ENDPOINT: (R.UNEXPECTED_ENDPOINT.label, "ปลายทางไม่ตรงกับที่คาดไว้"),
    R.CANCELLED: (R.CANCELLED.label, "ยกเลิก"),
    R.NOT_TESTED: (R.NOT_TESTED.label, "ไม่ได้ทดสอบ"),
    R.MISSING_ORIGIN: (R.MISSING_ORIGIN.label, "ไม่มีข้อมูล Origin"),
    RouteStatus.ROUTED: (RouteStatus.ROUTED.label, "เส้นทางตรงตามที่คาดไว้"),
    RouteStatus.OTHER: (RouteStatus.OTHER.label, "ผู้ให้บริการรายอื่น"),
    RouteStatus.NOT_ROUTED: (RouteStatus.NOT_ROUTED.label, "ไม่ได้ผ่านเส้นทางที่คาดไว้"),
    RouteStatus.UNVERIFIED: (RouteStatus.UNVERIFIED.label, "ยังยืนยันไม่ได้"),
    RouteStatus.DNS_FAILED: (RouteStatus.DNS_FAILED.label, "DNS ล้มเหลว"),
    RouteStatus.NOT_TESTED: (RouteStatus.NOT_TESTED.label, "ไม่ได้ทดสอบ"),
    # The other combined results have the wording of the route status and of the assessment.
    C.EXPOSED: (C.EXPOSED.label, "เส้นทางตรงตามที่คาดไว้ — แต่เข้าถึงโดยตรงได้"),
    C.POTENTIAL: (C.POTENTIAL.label, "เส้นทางตรงตามที่คาดไว้ — อาจเข้าถึงโดยตรงได้"),
    C.UNREACHABLE: (C.UNREACHABLE.label, "เส้นทางตรงตามที่คาดไว้ — เข้าถึง Origin ไม่ได้"),
    C.REVIEW: (C.REVIEW.label, "เส้นทางตรงตามที่คาดไว้ — ต้องตรวจสอบเพิ่มเติม"),
    C.UNTESTED: (C.UNTESTED.label, "เส้นทางตรงตามที่คาดไว้ — ยังไม่ได้ทดสอบ"),
    C.UNVERIFIED: (C.UNVERIFIED.label, "ยังยืนยันเส้นทางไม่ได้"),
    "2xx": ("2xx Success", "2xx สำเร็จ"),
    "3xx": ("3xx Redirect", "3xx เปลี่ยนเส้นทาง"),
    "4xx": ("4xx Client Error", "4xx ข้อผิดพลาดฝั่งไคลเอนต์"),
    "5xx": ("5xx Server Error", "5xx ข้อผิดพลาดฝั่งเซิร์ฟเวอร์"),
    "timeout": (R.TIMEOUT.label, "หมดเวลาเชื่อมต่อ"),
    "refused": (R.REFUSED.label, "ถูกปฏิเสธการเชื่อมต่อ"),
    "tls": (R.TLS_FAILED.label, "ตรวจสอบ TLS ไม่ผ่าน"),
    "dns": (R.DNS_FAILED.label, "DNS ล้มเหลว"),
    "network": (R.NETWORK_ERROR.label, "ข้อผิดพลาดของเครือข่าย"),
    "cancelled": (R.CANCELLED.label, "ยกเลิก"),
    "untested": (R.NOT_TESTED.label, "ไม่ได้ทดสอบ"),
    TlsState.VERIFIED: (TlsState.VERIFIED.value, "ตรวจสอบผ่าน"),
    TlsState.FAILED: (TlsState.FAILED.value, "ตรวจสอบไม่ผ่าน"),
    TlsState.UNUSED: (TlsState.UNUSED.value, "ไม่ได้ใช้ (HTTP)"),
    TlsState.UNKNOWN: (TlsState.UNKNOWN.value, "ไม่เสร็จสมบูรณ์"),
    Remediation.NONE: (Remediation.NONE.label, "—"),
    Remediation.OPEN: (Remediation.OPEN.label, "เปิดอยู่"),
    Remediation.PENDING: (Remediation.PENDING.label, "รอลูกค้าดำเนินการ"),
    Remediation.UNDER_REVIEW: (Remediation.UNDER_REVIEW.label, "อยู่ระหว่างตรวจสอบ"),
    Remediation.REMEDIATED: (Remediation.REMEDIATED.label, "แก้ไขแล้ว"),
    Remediation.ACCEPTED: (Remediation.ACCEPTED.label, "ยอมรับข้อยกเว้น"),
}

TEXTS: dict[str, tuple[str, str]] = {
    "title": ("Direct Access Assessment", "รายงานผลการตรวจสอบการเข้าถึงโดยตรง"),
    "prepared_for": ("Prepared for", "จัดทำสำหรับ"),
    "prepared_by": ("Prepared by", "จัดทำโดย"),
    "provider": ("Service provider", "ผู้ให้บริการ"),
    "inspected": ("Inspected", "วันที่ตรวจสอบ"),
    "generated": ("Report created", "วันที่จัดทำรายงาน"),
    "period": ("Inspection period", "ช่วงเวลาตรวจสอบ"),
    "network": ("Testing network", "เครือข่ายที่ใช้ทดสอบ"),
    "not_recorded": ("Not recorded", "ไม่ได้บันทึก"),
    "scope": ("Scope", "ขอบเขต"),
    "scope_default": (
        "{apps} applications and {origins} configured origins, as listed in this report",
        "แอปพลิเคชัน {apps} รายการ และ Origin ที่กำหนดไว้ {origins} รายการ ตามที่ระบุในรายงานนี้",
    ),
    "status": ("Status of the inspection", "สถานะการตรวจสอบ"),
    "completed": ("Completed", "เสร็จสมบูรณ์"),
    "cancelled": ("Cancelled; the results are partial", "ถูกยกเลิก ผลลัพธ์ไม่ครบถ้วน"),
    "interrupted": ("Interrupted; the results are partial", "ถูกขัดจังหวะ ผลลัพธ์ไม่ครบถ้วน"),
    "retest_status": ("Includes reviewed retests of {dates}", "รวมผลทดสอบซ้ำที่ตรวจทานแล้วเมื่อ {dates}"),
    "is_retest": ("Retest of the inspection of {date}", "ทดสอบซ้ำของการตรวจสอบเมื่อ {date}"),
    "summary": ("Summary", "สรุปผล"),
    "applications": ("Applications", "แอปพลิเคชัน"),
    "origins": ("Origins", "Origin"),
    "total_apps": ("Total applications", "แอปพลิเคชันทั้งหมด"),
    "by_route": ("Applications by route status", "แอปพลิเคชันตามสถานะเส้นทาง"),
    "by_combined": ("Applications by combined result", "แอปพลิเคชันตามผลรวม"),
    "combined": (
        "Cloud WAF route and direct access", "เส้นทาง Cloud WAF และการเข้าถึงโดยตรง"
    ),
    "exposed": (
        "Routed to the provider, but directly accessible",
        "เส้นทางไปยังผู้ให้บริการ แต่ยังเข้าถึงโดยตรงได้",
    ),
    "exposed_none": (
        "None of the applications that DNS leads to the expected provider has confirmed direct "
        "access. This does not confirm that direct access is blocked.",
        "ไม่พบแอปพลิเคชันที่ DNS ชี้ไปยังผู้ให้บริการที่คาดไว้และยืนยันว่าเข้าถึงโดยตรงได้ "
        "ทั้งนี้ไม่ได้ยืนยันว่าการเข้าถึงโดยตรงถูกปิดกั้น",
    ),
    "confirmed_at": ("Confirmed Origins", "Origin ที่ยืนยันแล้ว"),
    "by_provider": ("Applications by detected provider", "แอปพลิเคชันตามผู้ให้บริการที่ตรวจพบ"),
    "by_normal": ("Normal response by application", "ผลการเข้าถึงปกติตามแอปพลิเคชัน"),
    "by_direct": ("Direct response by origin", "ผลการเข้าถึงโดยตรงตาม Origin"),
    "routes": ("Route and providers", "เส้นทางและผู้ให้บริการ"),
    "responses": ("HTTP responses", "การตอบกลับ HTTP"),
    "not_detected": ("Not detected", "ตรวจไม่พบ"),
    "filter": ("Filter", "ตัวกรอง"),
    "outside": (
        "{n} more origins are outside the filter", "มี Origin อีก {n} รายการที่อยู่นอกตัวกรอง"
    ),
    "no_origin": ("Applications without origin information", "แอปพลิเคชันที่ไม่มีข้อมูล Origin"),
    "total_origins": ("Total configured origins", "Origin ที่กำหนดไว้ทั้งหมด"),
    "responding": ("Origins with an HTTP response", "Origin ที่ตอบกลับ HTTP"),
    "by_app": ("Applications by final assessment", "แอปพลิเคชันตามผลประเมินสุดท้าย"),
    "by_origin": ("Origins by final assessment", "Origin ตามผลประเมินสุดท้าย"),
    "findings": ("Findings", "ข้อค้นพบ"),
    "limitations": ("Limitations", "ข้อจำกัด"),
    "actions": ("Recommended actions", "ข้อเสนอแนะ"),
    "action_required": ("Applications requiring action", "แอปพลิเคชันที่ต้องดำเนินการ"),
    "all_results": ("Results of all applications", "ผลลัพธ์ของทุกแอปพลิเคชัน"),
    "continued": ("continued", "ต่อ"),
    "nothing": ("No entries.", "ไม่มีรายการ"),
    "no_action": (
        "No application was marked for action in this inspection. This is not a confirmation that "
        "direct access is blocked; see the limitations.",
        "ไม่มีแอปพลิเคชันที่ถูกระบุว่าต้องดำเนินการในการตรวจสอบครั้งนี้ ทั้งนี้ไม่ได้เป็นการยืนยันว่า"
        "การเข้าถึงโดยตรงถูกปิดกั้น โปรดดูข้อจำกัด",
    ),
    "no_retest": ("No retest was recorded for this inspection.", "ไม่มีการทดสอบซ้ำสำหรับการตรวจสอบนี้"),
    # Columns
    "c_app": ("Application Name", "ชื่อแอปพลิเคชัน"),
    "c_domain": ("Domain", "โดเมน"),
    "c_route": ("Route Status", "สถานะเส้นทาง"),
    "c_combined": ("Combined Result", "ผลรวม"),
    "c_origin_combined": ("Combined Result of the Origin", "ผลรวมของ Origin"),
    "c_expected": ("Expected Provider", "ผู้ให้บริการที่คาดไว้"),
    "c_detected": ("Detected Provider", "ผู้ให้บริการที่ตรวจพบ"),
    "c_keyword": ("Matched Keyword", "คำสำคัญที่ตรงกัน"),
    "c_rule": ("Matched Mapping Rule", "กฎที่ตรงกัน"),
    "c_value": ("Matched DNS Value", "ค่า DNS ที่ตรงกัน"),
    "c_cname": ("CNAME", "CNAME"),
    "c_ipv4": ("IPv4 Addresses", "ที่อยู่ IPv4"),
    "c_ipv6": ("IPv6 Addresses", "ที่อยู่ IPv6"),
    "c_route_reason": ("Basis of the Route Status", "เหตุผลประกอบสถานะเส้นทาง"),
    "c_resolver": ("DNS Server", "เซิร์ฟเวอร์ DNS"),
    "c_origin_count": ("Configured Origins", "จำนวน Origin"),
    "c_normal": ("Normal Response", "ผลการเข้าถึงปกติ"),
    "c_direct": ("Direct Response", "ผลการเข้าถึงโดยตรง"),
    "c_response": ("Direct Response", "ผลการเข้าถึงโดยตรง"),
    "c_auto": ("Automatic Result", "ผลประเมินอัตโนมัติ"),
    "c_final": ("Final Assessment", "ผลประเมินสุดท้าย"),
    "c_remarks": ("Remarks", "หมายเหตุ"),
    "c_recommendation": ("Recommendation", "ข้อเสนอแนะ"),
    "c_remediation": ("Remediation Status", "สถานะการแก้ไข"),
    "c_origin": ("Configured Origin", "Origin ที่กำหนด"),
    "c_endpoint": ("Actual Connected Endpoint", "ปลายทางที่เชื่อมต่อจริง"),
    "c_protocol": ("Protocol", "โปรโตคอล"),
    "c_port": ("Port", "พอร์ต"),
    "c_path": ("Path", "พาธ"),
    "c_status": ("HTTP Status", "สถานะ HTTP"),
    "c_reason": ("HTTP Status Text", "ข้อความสถานะ HTTP"),
    "c_tls": ("TLS Result", "ผล TLS"),
    "c_error": ("Connection Error", "ข้อผิดพลาดการเชื่อมต่อ"),
    "c_time": ("Response Time (ms)", "เวลาตอบสนอง (ms)"),
    "c_redirect": ("Redirect Information", "ข้อมูลการเปลี่ยนเส้นทาง"),
    "c_technical": ("Technical Result", "ผลทางเทคนิค"),
    "c_assessment": ("Assessment", "ผลประเมิน"),
    "c_reasoning": ("Basis of the Assessment", "เหตุผลประกอบผลประเมิน"),
    "c_owner": ("Application Owner", "ผู้ดูแลแอปพลิเคชัน"),
    "c_environment": ("Environment", "สภาพแวดล้อม"),
    "c_finding": ("Finding", "ข้อค้นพบ"),
    "c_access": ("Access Type", "ประเภทการเข้าถึง"),
    "c_url": ("URL", "URL"),
    "c_title": ("Page Title", "ชื่อหน้าเว็บ"),
    "c_content": ("Content Type", "ประเภทเนื้อหา"),
    "c_length": ("Content Length", "ขนาดเนื้อหา"),
    "c_server": ("Server Header", "ส่วนหัว Server"),
    "c_tested": ("Tested At", "เวลาทดสอบ"),
    "c_notes": ("Notes", "ข้อสังเกต"),
    "c_health": ("Origin Health (external source)", "สถานะ Origin (จากแหล่งภายนอก)"),
    "c_original": ("Original Assessment", "ผลประเมินเดิม"),
    "c_original_response": ("Original Direct Response", "ผลเข้าถึงโดยตรงเดิม"),
    "c_retested": ("Retested At", "เวลาทดสอบซ้ำ"),
    "c_retest_response": ("Retest Direct Response", "ผลเข้าถึงโดยตรงจากการทดสอบซ้ำ"),
    "c_retest_final": ("Retest Assessment", "ผลประเมินจากการทดสอบซ้ำ"),
    "c_changed": ("Changed", "เปลี่ยนแปลง"),
    "c_reviewed": ("Reviewed", "ตรวจทานแล้ว"),
    "c_topic": ("Topic", "หัวข้อ"),
    "c_explanation": ("Explanation", "คำอธิบาย"),
    "retests": ("Retest comparison", "เปรียบเทียบผลการทดสอบซ้ำ"),
    "yes": ("Yes", "ใช่"),
    "no": ("No", "ไม่"),
    "normal": ("Normal Access", "การเข้าถึงปกติ"),
    "direct": ("Direct Access", "การเข้าถึงโดยตรง"),
    "answered": ("{n} of {all} origins answered", "ตอบกลับ {n} จาก {all} Origin"),
    "untested": (", {n} not tested", " ไม่ได้ทดสอบ {n}"),
    "none_configured": ("No origin configured", "ไม่ได้กำหนด Origin"),
    # Findings
    "f_exposed": (
        "{n} of {all} applications that DNS leads to the expected provider can still be reached "
        "directly at an origin: {apps}.",
        "แอปพลิเคชัน {n} จาก {all} รายการที่ DNS ชี้ไปยังผู้ให้บริการที่คาดไว้ ยังเข้าถึง Origin "
        "โดยตรงได้: {apps}",
    ),
    "f_route": (
        "DNS of {n} of {all} applications matches the expected provider.",
        "DNS ของแอปพลิเคชัน {n} จาก {all} รายการตรงกับผู้ให้บริการที่คาดไว้",
    ),
    "f_other": (
        "DNS of {n} of {all} applications matches another provider than expected.",
        "DNS ของแอปพลิเคชัน {n} จาก {all} รายการตรงกับผู้ให้บริการรายอื่น",
    ),
    "f_not_routed": (
        "DNS of {n} of {all} applications leads directly to a configured origin.",
        "DNS ของแอปพลิเคชัน {n} จาก {all} รายการชี้ไปยัง Origin ที่กำหนดไว้โดยตรง",
    ),
    "f_unverified": (
        "The route of {n} of {all} applications could not be verified from DNS. This does not show "
        "that they bypass the provider.",
        "ยืนยันเส้นทางของแอปพลิเคชัน {n} จาก {all} รายการจาก DNS ไม่ได้ "
        "ทั้งนี้ไม่ได้แสดงว่าทราฟฟิกไม่ผ่านผู้ให้บริการ",
    ),
    "f_confirmed": (
        "Direct access is confirmed for {n} of {all} origins ({apps}).",
        "ยืนยันว่าเข้าถึง Origin โดยตรงได้ {n} จาก {all} รายการ ({apps})",
    ),
    "f_responding": (
        "{n} of {all} origins returned an HTTP response from the testing network. A response alone "
        "does not establish that it came from the application.",
        "Origin {n} จาก {all} รายการตอบกลับ HTTP จากเครือข่ายที่ใช้ทดสอบ การตอบกลับเพียงอย่างเดียว"
        "ไม่ได้ยืนยันว่ามาจากแอปพลิเคชันนั้น",
    ),
    "f_unreachable": (
        "{n} of {all} origins could not be reached from the testing network. The cause is not "
        "established, and this is no proof of an allowlist.",
        "ไม่สามารถเข้าถึง Origin {n} จาก {all} รายการจากเครือข่ายที่ใช้ทดสอบ ยังไม่ทราบสาเหตุ "
        "และไม่ใช่หลักฐานว่ามีการกำหนด allowlist",
    ),
    "f_review": (
        "{n} of {all} origins need a review or could not be judged.",
        "Origin {n} จาก {all} รายการต้องตรวจสอบเพิ่มเติมหรือยังสรุปไม่ได้",
    ),
    "f_missing": (
        "Applications without origin information: {n}. Direct access was not tested for them.",
        "แอปพลิเคชัน {n} รายการไม่มีข้อมูล Origin จึงไม่ได้ทดสอบการเข้าถึงโดยตรง",
    ),
    "f_untested": (
        "{n} of {all} origins were not tested.",
        "Origin {n} จาก {all} รายการไม่ได้ทดสอบ",
    ),
    "f_partial": (
        "The inspection did not finish. Only {done} of {planned} steps were done.",
        "การตรวจสอบไม่เสร็จสมบูรณ์ ดำเนินการได้ {done} จาก {planned} ขั้นตอน",
    ),
    "f_excluded": (
        "Inventory entries left out because their data was invalid: {n}.",
        "รายการ {n} รายการไม่ถูกตรวจสอบเนื่องจากข้อมูลไม่ถูกต้อง",
    ),
    # Recommendations by final assessment. Used only where no engineer entered one.
    "r_confirmed": (
        "Allow connections to the origin only from the addresses of the Cloud WAF service, then "
        "request a retest.",
        "อนุญาตให้เชื่อมต่อ Origin เฉพาะจากที่อยู่ IP ของบริการ Cloud WAF จากนั้นขอทดสอบซ้ำ",
    ),
    "r_observed": (
        "Find out which system answered at the origin address, and restrict it to the Cloud WAF "
        "if it serves the application.",
        "ตรวจสอบว่าระบบใดตอบกลับจากที่อยู่ Origin และจำกัดการเข้าถึงให้เฉพาะ Cloud WAF "
        "หากระบบนั้นให้บริการแอปพลิเคชัน",
    ),
    "r_review": (
        "Review the evidence with the application owner. The origin accepted a connection or the "
        "result is not clear.",
        "ตรวจสอบหลักฐานร่วมกับผู้ดูแลแอปพลิเคชัน เนื่องจาก Origin รับการเชื่อมต่อหรือผลลัพธ์ยังไม่ชัดเจน",
    ),
    "r_inconclusive": (
        "Repeat the test, and compare it with the firewall policy and logs of the origin.",
        "ทดสอบซ้ำ และเปรียบเทียบกับนโยบายและบันทึกของไฟร์วอลล์ที่ Origin",
    ),
    "r_route": (
        "Check the DNS record of the domain against the onboarding data of the Cloud WAF.",
        "ตรวจสอบระเบียน DNS ของโดเมนเทียบกับข้อมูล Onboarding ของ Cloud WAF",
    ),
    "r_origin": ("Provide the origin address, so that it can be tested.",
                 "แจ้งที่อยู่ Origin เพื่อให้สามารถทดสอบได้"),
    # Limitations and methodology
    "l_view": (
        "The results show what was observed from one network at the stated time. Other networks "
        "can have different access.",
        "ผลลัพธ์แสดงสิ่งที่พบจากเครือข่ายเดียว ณ เวลาที่ระบุ เครือข่ายอื่นอาจเข้าถึงได้แตกต่างกัน",
    ),
    "l_firewall": (
        "A timeout, a refused connection or a TLS error does not prove a firewall policy or an "
        "allowlist. The policy itself was not inspected.",
        "การหมดเวลา การปฏิเสธการเชื่อมต่อ หรือข้อผิดพลาด TLS ไม่ใช่หลักฐานของนโยบายไฟร์วอลล์หรือ allowlist "
        "และไม่ได้ตรวจสอบตัวนโยบายโดยตรง",
    ),
    "l_dns": (
        "A matching CNAME record is evidence of the routing configuration. It does not prove that "
        "traffic passes through the Cloud WAF.",
        "ระเบียน CNAME ที่ตรงกันเป็นหลักฐานของการตั้งค่าเส้นทาง ไม่ได้พิสูจน์ว่าทราฟฟิกผ่าน Cloud WAF",
    ),
    "l_scope": (
        "Only the listed addresses were tested. Other addresses of an application were not "
        "searched for.",
        "ทดสอบเฉพาะที่อยู่ที่ระบุไว้ ไม่มีการค้นหาที่อยู่อื่นของแอปพลิเคชัน",
    ),
    "l_health": (
        "Origin health was supplied by an external source and was not verified.",
        "สถานะ Origin ได้มาจากแหล่งภายนอกและไม่ได้ตรวจสอบยืนยัน",
    ),
    "m_dns": ("DNS verification", "การตรวจสอบ DNS"),
    "m_dns_text": (
        "The domain is looked up with nslookup. Its CNAME chain and addresses are compared with "
        "the expected CNAME and with the mapping rules of all known providers. The report uses the "
        "rules that applied at the time of the inspection.",
        "ค้นหาโดเมนด้วย nslookup แล้วเปรียบเทียบ CNAME และที่อยู่ IP กับ CNAME ที่คาดไว้ "
        "และกฎของผู้ให้บริการทุกรายที่รู้จัก รายงานใช้กฎที่มีผล ณ เวลาที่ตรวจสอบ",
    ),
    "m_routed": (
        "DNS matches the expected provider. This does not prove that requests pass through it.",
        "DNS ตรงกับผู้ให้บริการที่คาดไว้ แต่ไม่ได้พิสูจน์ว่าคำขอผ่านผู้ให้บริการนั้น",
    ),
    "m_other_provider": (
        "DNS matches another known provider than the expected one.",
        "DNS ตรงกับผู้ให้บริการรายอื่นที่รู้จัก ซึ่งไม่ใช่รายที่คาดไว้",
    ),
    "m_not_routed": (
        "DNS leads directly to an origin that is configured in the inventory.",
        "DNS ชี้ไปยัง Origin ที่กำหนดไว้ในรายการโดยตรง",
    ),
    "m_unverified": (
        "The DNS answer does not decide the route. A missing CNAME or an unknown name proves "
        "nothing.",
        "คำตอบ DNS ไม่เพียงพอที่จะระบุเส้นทาง การไม่มี CNAME หรือชื่อที่ไม่รู้จักไม่ได้พิสูจน์สิ่งใด",
    ),
    "m_dns_failed": (
        "DNS returned no address for the domain.",
        "DNS ไม่ได้ส่งคืนที่อยู่ของโดเมน",
    ),
    "m_combined_text": (
        "Joins the route status and the final assessment of an application. Only a route that DNS "
        "verifies is called routed. One origin with confirmed direct access decides the result, "
        "whatever the other origins show. For other routes, the final assessment says what the "
        "origins showed.",
        "รวมสถานะเส้นทางกับผลประเมินสุดท้ายของแอปพลิเคชัน โดยจะถือว่าเส้นทางตรงตามที่คาดไว้เมื่อ DNS ยืนยันเท่านั้น "
        "หากมี Origin ที่ยืนยันว่าเข้าถึงโดยตรงได้เพียงรายการเดียว จะใช้ผลนั้นไม่ว่า Origin อื่นจะเป็นอย่างไร "
        "สำหรับเส้นทางอื่น ให้ดูสิ่งที่พบจาก Origin ในผลประเมินสุดท้าย",
    ),
    "m_routed_exposed": (
        "DNS leads to the expected provider, and direct access is confirmed for at least one "
        "origin.",
        "DNS ชี้ไปยังผู้ให้บริการที่คาดไว้ และยืนยันว่าเข้าถึงโดยตรงได้อย่างน้อยหนึ่ง Origin",
    ),
    "m_routed_potential_exposure": (
        "An origin address answered with HTTP, but it is not established that the application "
        "answered. A status such as 200 or 403 alone decides nothing.",
        "ที่อยู่ Origin ตอบกลับด้วย HTTP แต่ยังไม่ยืนยันว่าเป็นแอปพลิเคชัน "
        "สถานะเช่น 200 หรือ 403 เพียงอย่างเดียวไม่เพียงพอที่จะสรุป",
    ),
    "m_routed_origin_unreachable": (
        "No origin could be reached from the testing network. This does not prove an allowlist.",
        "ไม่สามารถเข้าถึง Origin ใดจากเครือข่ายที่ใช้ทดสอบ แต่ไม่ใช่หลักฐานว่ามีการกำหนด allowlist",
    ),
    "m_routed_review_required": (
        "The evidence of an origin needs a person, for example after a TLS error or when another "
        "endpoint answered.",
        "หลักฐานของ Origin ต้องให้บุคคลตรวจสอบ เช่น หลังเกิดข้อผิดพลาด TLS หรือเมื่อปลายทางอื่นตอบกลับ",
    ),
    "m_routed_not_tested": (
        "No origin was tested, for example because none is configured.",
        "ไม่ได้ทดสอบ Origin เช่น เนื่องจากไม่ได้กำหนดไว้",
    ),
    "m_colors": ("Colours of HTTP responses", "สีของการตอบกลับ HTTP"),
    "m_colors_text": (
        "Green, blue, orange and red stand for the classes 2xx, 3xx, 4xx and 5xx of the protocol. "
        "They are no judgement about security: a green direct response means that the origin "
        "answered.",
        "สีเขียว น้ำเงิน ส้ม และแดง แทนกลุ่มสถานะ 2xx 3xx 4xx และ 5xx ของโปรโตคอล "
        "ไม่ใช่การตัดสินด้านความปลอดภัย "
        "การตอบกลับโดยตรงที่เป็นสีเขียวหมายความว่า Origin ตอบกลับ",
    ),
    "m_normal_text": (
        "One HTTP GET request to the configured address, connected the way the testing computer "
        "resolves the domain.",
        "ส่งคำขอ HTTP GET หนึ่งครั้งไปยังที่อยู่ที่กำหนด โดยเชื่อมต่อตามที่เครื่องทดสอบแปลงชื่อโดเมน",
    ),
    "m_direct_text": (
        "The same request is connected to each configured origin. Host name, SNI and certificate "
        "check stay those of the application.",
        "ส่งคำขอเดียวกันไปยัง Origin ที่กำหนดแต่ละรายการ "
        "โดยคงชื่อโฮสต์ SNI และการตรวจสอบใบรับรองของแอปพลิเคชันไว้",
    ),
    "m_limits": ("What was not done", "สิ่งที่ไม่ได้ดำเนินการ"),
    "m_limits_text": (
        "No sign-in, no changes, no attack payloads, no search for origins and no scan of address "
        "ranges. Redirects are recorded but not followed. Certificates are always verified.",
        "ไม่มีการลงชื่อเข้าใช้ ไม่มีการเปลี่ยนแปลงข้อมูล ไม่ใช้เพย์โหลดโจมตี ไม่ค้นหา Origin และไม่สแกนช่วงที่อยู่ "
        "บันทึกการเปลี่ยนเส้นทางแต่ไม่ติดตาม และตรวจสอบใบรับรองเสมอ",
    ),
    "m_confirmed": (
        "The origin returned a success status with the same content or the same page title as the "
        "public address, or an engineer confirmed it.",
        "Origin ตอบสถานะสำเร็จพร้อมเนื้อหาหรือชื่อหน้าเดียวกับที่อยู่สาธารณะ หรือวิศวกรยืนยันแล้ว",
    ),
    "m_observed": (
        "The origin address answered with HTTP. It is not established that the application "
        "answered. A status such as 403 is a response, not a network block.",
        "ที่อยู่ Origin ตอบกลับด้วย HTTP แต่ยังไม่ยืนยันว่าเป็นแอปพลิเคชัน สถานะเช่น 403 "
        "คือการตอบกลับ ไม่ใช่การปิดกั้นในระดับเครือข่าย",
    ),
    "m_unreachable": (
        "No connection could be made from the testing network. The cause is not established.",
        "ไม่สามารถเชื่อมต่อจากเครือข่ายที่ใช้ทดสอบ และยังไม่ทราบสาเหตุ",
    ),
    "m_review": (
        "The evidence is contradictory or needs a person, for example after a TLS error.",
        "หลักฐานขัดแย้งกันหรือต้องให้บุคคลตรวจสอบ เช่น หลังเกิดข้อผิดพลาด TLS",
    ),
    "m_inconclusive": (
        "The test ended without a usable answer.",
        "การทดสอบสิ้นสุดโดยไม่ได้คำตอบที่ใช้ได้",
    ),
    "m_not_tested": (
        "There is no result, for example because no origin is configured.",
        "ไม่มีผลลัพธ์ เช่น เนื่องจากไม่ได้กำหนด Origin",
    ),
    "m_manual": ("Manual assessment", "การประเมินโดยวิศวกร"),
    "m_manual_text": (
        "Engineers can add an assessment with their name and reason. The observations and the "
        "automatic result are kept unchanged.",
        "วิศวกรสามารถเพิ่มผลประเมินพร้อมชื่อและเหตุผล โดยข้อมูลที่พบและผลอัตโนมัติจะไม่ถูกแก้ไข",
    ),
    "m_settings": ("Settings", "การตั้งค่า"),
    "m_settings_text": (
        "Resolver {resolver}; time limit {timeout} s; retries {retries}; parallel applications "
        "{workers}; at least {interval} ms between requests; engine {engine}.",
        "Resolver {resolver}; เวลาจำกัด {timeout} วินาที; ลองซ้ำ {retries} ครั้ง; ทดสอบพร้อมกัน {workers} "
        "แอปพลิเคชัน; เว้นระหว่างคำขออย่างน้อย {interval} ms; เครื่องมือ {engine}",
    ),
}  # fmt: skip


class Wording:
    def __init__(self, language: str) -> None:
        self.language = language if language in LANGUAGES else "en"
        self._column = 1 if self.language == "th" else 0

    def __call__(self, key: str, **values: object) -> str:
        text = TEXTS[key][self._column]
        return text.format(**values) if values else text

    def label(self, value: object) -> str:
        return LABELS[value][self._column].strip()
