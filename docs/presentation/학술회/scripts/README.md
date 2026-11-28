# 05_WorkSense 발표자료 만들기

학습 결과(`docs/figures/model/results.json`, `extra.json`)가 바뀌면 아래 순서로 두 버전과 대본, 숫자 출처를 다시 만든다.

```bash
uv run --no-project --with python-pptx --with pillow python docs/presentation/학술회/scripts/build_deck.py <테스트 개수>   # 20분 버전
uv run --no-project --with python-pptx python docs/presentation/학술회/scripts/build_short.py                           # 7분 버전 (20분 버전에서)
uv run --no-project --with python-pptx python docs/presentation/학술회/scripts/make_script.py 20                        # 20분 대본
uv run --no-project --with python-pptx python docs/presentation/학술회/scripts/make_script.py 7                         # 7분 대본
python3 docs/presentation/학술회/scripts/make_sources.py <테스트 개수>                                                   # 숫자 출처
```

- 테스트 개수는 `uv run pytest -q`의 통과 개수다.
- `build_deck.py`는 11/18 학술회 자료 `docs/presentation/학술회/WorkSense_김도형.pptx`와 git에 없는 하드웨어 사진 `docs/figures/hardware/hw3~hw6`을 읽는다.
- `build_short.py` 끝부분에 사용자가 PowerPoint에서 직접 고친 것(표지 큰 판단 엔진 그림, 2장 제목, 하드웨어 사진 설명 폭)을 다시 적용하는 코드가 있다. **pptx를 직접 고쳤다면 다시 만들기 전에 그 수정을 이 스크립트에 옮겨 적는다.** 그러지 않으면 덮어써진다.

## 2026-11-24부터: 7분 버전은 사용자 원본

`05_WorkSense.pptx`(7분 버전)에는 사용자가 PowerPoint에서 넣은 사진(6장 데이터 수집 장면)과 애니메이션(그 사진이 클릭하면 사라짐)이 있다. 애니메이션은 이 스크립트들이 만들지 않으므로 **`build_short.py`로 7분 버전을 다시 만들지 않는다.** 숫자가 바뀌면 원본 파일에서 해당 글자·차트 값만 바꾼다. 20분 버전은 계속 `build_deck.py`로 만들어도 된다. `build_short.py`는 7분 버전을 처음 만든 방법의 기록으로 남긴다.

## 글꼴: PowerPoint 기본 글꼴만 (학술회 공지, 2026-11-24)

발표 PC에서 깨지지 않게 맥 전용 글꼴(Apple SD Gothic Neo, Menlo)을 맑은 고딕, Consolas로 바꾼다. 맑은 고딕이 약 15% 넓어서 줄이 넘치는 문단은 글자 크기를 줄인다. **20분 버전을 다시 만들면 원래 글꼴로 돌아가므로 아래 두 단계를 꼭 한다.**

```bash
cp docs/presentation/학술회/05_WorkSense_20분버전.pptx /tmp/before_font.pptx
python3 docs/presentation/학술회/scripts/fix_fonts.py docs/presentation/학술회/05_WorkSense_20분버전.pptx
uv run --no-project --with python-pptx --with pillow python docs/presentation/학술회/scripts/fit_text.py /tmp/before_font.pptx docs/presentation/학술회/05_WorkSense_20분버전.pptx
```

글자 폭은 Mac PowerPoint에 들어 있는 맑은 고딕 파일(`/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts/`)로 잰다.
