# 발표자료

| 폴더 | 발표 | 상태 |
| --- | --- | --- |
| [학술회/](학술회/) | 인공지능전공 학술회 (2026-11-24). 7분 버전 `05_WorkSense.pptx`, 20분 버전, 대본, 숫자 출처 | 끝남 |
| [인공지능서비스개발2/](인공지능서비스개발2/) | 인공지능서비스개발 II. 기획발표, 중간발표, 최종발표 | 최종발표 남음 |
| [네트워크서비스/](네트워크서비스/) | 네트워크서비스. 최종발표 | 최종발표 남음 |

학술회 자료를 만든 스크립트는 [학술회/scripts/](학술회/scripts/)에 있다.

## 수업 최종발표

두 수업의 `최종발표.pptx`는 학술회 7분 버전(`학술회/05_WorkSense.pptx`)을 복사하고 표지와 끝 장의 '인공지능전공 학술회'만 수업명으로 바꾼 것이다. 6장 사진과 '클릭하면 사라짐' 애니메이션도 그대로 있다.

```bash
uv run --no-project --with python-pptx python docs/presentation/scripts/make_final_pptx.py          # 두 수업 pptx를 학술회 원본에서 다시 만들기
uv run --no-project --with python-pptx --with pypdf python docs/presentation/scripts/make_final_pdf.py docs/presentation/인공지능서비스개발2
uv run --no-project --with python-pptx --with pypdf python docs/presentation/scripts/make_final_pdf.py docs/presentation/네트워크서비스
```

- 수업별로 `최종발표.pptx`를 PowerPoint에서 직접 고쳤다면 `make_final_pptx.py`를 다시 돌리지 않는다. 고친 내용이 덮어써진다. PDF만 다시 만든다.
- PDF는 LibreOffice로 만든다. 이 맥에는 맑은 고딕이 PowerPoint 앱 안에만 있어서 LibreOffice가 손글씨체로 바꿔 버린다. 그래서 PDF용 임시 사본에서만 글꼴을 Apple SD 산돌고딕 Neo·Menlo로 바꾼다. 글자 모양이 PowerPoint 화면과 조금 다를 수 있다.
- PDF의 6장은 사진 쪽과 클릭 뒤 내용 쪽 두 쪽이라 PDF는 19쪽이다.
- PowerPoint에서 `파일 > 내보내기 > PDF`로 뽑으면 맑은 고딕 그대로 나온다. 다만 6장 사진이 내용을 가린 채로 한 쪽만 나온다.
