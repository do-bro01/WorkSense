# AI 기반 개인 작업환경 및 자세 관리 시스템

## Claude Code 프로젝트 개발 지침서

> 이 문서는 Claude Code가 본 프로젝트를 개발할 때 따라야 하는 **상위 수준의 프로젝트 설계 및 개발 지침서**이다.
>
> 프로젝트의 모든 구현은 이 문서의 목표와 범위를 우선적으로 따른다.
> 기능을 추가할 때는 "기술적으로 가능한가?"보다 **"2개월 안에 완성도 높은 대학 프로젝트로 만드는 데 필요한가?"**를 먼저 판단한다.

---

# 1. 프로젝트 개요

## 1.1 프로젝트명

**AI 기반 개인 작업환경 및 자세 관리 시스템**

영문 가칭:

**AI-Powered Personal Work Environment & Posture Management System**

---

## 1.2 프로젝트 목적

장시간 책상에서 공부하거나 작업하는 사용자의

- 작업 환경
- 자세
- 작업 시간

을 동시에 관찰하고,

각 데이터를 개별적으로 표시하는 것을 넘어 **현재 사용자의 작업 상황을 종합적으로 분석하여 적절한 행동 피드백을 제공하는 것**을 목표로 한다.

핵심 개념:

```text
환경 상태
+
사용자 자세
+
작업 시간
+
시간에 따른 변화
        ↓
통합 상황 분석
        ↓
사용자 행동 피드백
```

---

# 2. 핵심 문제 정의

기존의 일반적인 시스템은 다음과 같이 분리되어 있다.

```text
실내환경 모니터
→ 온도 / 습도 / CO₂ / 조도 표시

자세 분석 시스템
→ 사용자의 자세 분석

타이머
→ 작업 시간 측정
```

본 프로젝트는 이들을 단순히 한 화면에 표시하는 것이 목적이 아니다.

다음과 같이 **하나의 작업 상황으로 통합하는 것**이 핵심이다.

```text
사용자가 장시간 작업 중
        +
자세가 지속적으로 악화됨
        +
CO₂가 지속적으로 상승함
        +
온도/습도도 작업에 적합하지 않은 상태
        ↓
현재 작업 상황을 종합적으로 판단
        ↓
사용자에게 행동 권고
```

---

# 3. 가장 중요한 프로젝트 원칙

## 3.1 핵심 기능과 부가 기능을 명확히 분리한다

### 핵심 기능

반드시 구현해야 한다.

1. ESP32 센서 데이터 수집
2. Wi-Fi를 통한 서버 전송
3. 환경 데이터 저장
4. 웹 대시보드
5. 카메라 기반 Pose Landmarker
6. 자세 특징값 계산
7. 규칙 기반 자세 상태 판정
8. 환경 상태 판정
9. 환경 + 자세 + 작업시간 통합 분석
10. 사용자 피드백

---

### 부가 기능

시간이 남을 경우에만 구현한다.

- LLM 기반 자연어 코칭
- 사용자별 baseline calibration
- 장기 통계
- 환경/자세 변화 그래프
- 스마트폰 화면 지원
- 알림음
- LED
- 실제 디스플레이

---

### 우선순위가 낮은 기능

초기 개발에서 구현하지 않는다.

- Raspberry Pi 기반 독립형 시스템
- 실제 스마트 미러 제작
- 여러 사람 동시 추적
- 얼굴 인식
- 운동 자세 분석
- 의료적 자세 진단
- 원본 카메라 영상 저장
- 실시간 LLM 호출
- 과도하게 많은 센서 추가

---

# 4. 프로젝트의 핵심 가치

프로젝트를 설명할 때 다음과 같은 표현을 사용한다.

> "카메라 기반 자세 분석과 IoT 환경 센서를 이용하여 장시간 책상 작업자의 자세·환경·작업시간을 종합적으로 분석하고, 현재 작업 상황에 적합한 행동 피드백을 제공한다."

단순히 다음과 같이 설명하지 않는다.

> "AI 스마트 미러를 만든다."

또는

> "ESP32로 실내환경을 측정한다."

이러한 기능들은 이미 존재하는 기술이며 프로젝트의 차별점이 아니다.

---

# 5. 시스템 아키텍처

전체 시스템의 기본 구조는 다음과 같다.

```text
┌─────────────────────┐
│       ESP32         │
│                     │
│ Temperature         │
│ Humidity            │
│ CO₂                 │
│ Illuminance         │
└─────────┬───────────┘
          │ Wi-Fi
          │ HTTP
          ↓
┌─────────────────────┐
│       FastAPI       │
│       Backend       │
└─────────┬───────────┘
          │
          ↓
┌─────────────────────┐
│       SQLite        │
│      Database       │
└─────────┬───────────┘
          │
          │
          │
Camera ───┴──→ MediaPipe Pose Landmarker
                    │
                    ↓
              Pose Analyzer
                    │
                    ↓
          ┌─────────────────┐
          │ Context Engine  │
          │                 │
          │ Environment     │
          │ + Posture       │
          │ + Work Time     │
          │ + Trends        │
          └────────┬────────┘
                   │
            ┌──────┴──────┐
            ↓             ↓
       Rule Engine      LLM
            │             │
            └──────┬──────┘
                   ↓
            Web Dashboard
                   │
                   ↓
             User Feedback
```

---

# 6. 권장 기술 스택

## 6.1 Embedded

- ESP32
- Arduino IDE 또는 PlatformIO
- C/C++

---

## 6.2 Sensors

기본적으로 다음 센서를 사용한다.

### Temperature / Humidity

DHT22 또는 동급 센서

가능하다면 SHT 계열 센서도 고려할 수 있다.

### CO₂

우선순위:

1. SCD40 / SCD41
2. MH-Z19C

### Illuminance

BH1750

---

## 6.3 Backend

권장:

- Python
- FastAPI
- Uvicorn

불필요한 복잡성을 피한다.

초기 프로젝트에서 다음을 사용하지 않는다.

- Kubernetes
- Redis
- Kafka
- 복잡한 Message Broker
- AWS/GCP 등의 클라우드 인프라
- Microservice architecture

프로젝트 규모에 비해 과도한 복잡성을 추가하지 않는다.

---

## 6.4 Database

기본:

**SQLite**

데이터 규모상 PostgreSQL 등의 별도 DB 서버는 필요하지 않다.

---

## 6.5 Computer Vision

- Python
- MediaPipe Pose Landmarker
- OpenCV

카메라 원본 영상은 기본적으로 저장하지 않는다.

---

## 6.6 Frontend

기본 권장:

- React
- Vite

단, React가 프로젝트 진행을 지나치게 지연시키는 경우 일반 HTML/CSS/JavaScript를 사용해도 된다.

프론트엔드 프레임워크 자체가 프로젝트의 핵심이 아니다.

---

## 6.7 LLM

LLM은 선택적인 보조 기능이다.

사용 가능한 API는 프로젝트 진행 상황과 비용에 따라 선택한다.

중요한 원칙:

> LLM은 센서값이나 카메라 영상을 직접 판정하는 핵심 판단 엔진이 아니다.

---

# 7. 환경 데이터 처리

환경 데이터는 기본적으로 **규칙 기반 알고리즘**으로 처리한다.

예:

```text
CO₂
↓
정상 / 주의 / 환기 권장
```

```text
Temperature
↓
낮음 / 적정 / 높음
```

```text
Humidity
↓
낮음 / 적정 / 높음
```

```text
Illuminance
↓
어두움 / 적정 / 과도함
```

정확한 임계값은 구현 단계에서 관련 기준과 센서 특성을 확인하여 별도의 설정값으로 관리한다.

하드코딩하지 않는다.

예:

```python
CO2_WARNING_THRESHOLD = ...
CO2_ALERT_THRESHOLD = ...
```

---

# 8. 센서 데이터 노이즈 처리

센서값 하나만으로 즉시 상태를 변경하지 않는다.

예:

```text
Raw Sensor Data
       ↓
Moving Average / EMA
       ↓
Smoothed Data
       ↓
Rule Engine
```

특히 CO₂는 순간적인 값보다 일정 시간의 변화와 지속성이 중요하다.

따라서 다음을 고려한다.

- Moving Average
- Exponential Moving Average
- 지속시간 조건
- 상태 전이 hysteresis

---

# 9. 자세 분석

## 9.1 기본 원칙

MediaPipe는 "자세가 좋다/나쁘다"를 판단하는 AI가 아니다.

MediaPipe의 역할:

```text
Camera
 ↓
Pose Landmarks
 ↓
Feature Extraction
```

그 후 프로젝트가 직접 자세 상태를 판정한다.

---

# 10. 자세 분석 범위

2개월 프로젝트에서는 다음 세 가지 정도로 제한한다.

## 10.1 Forward Head

머리가 어깨보다 전방으로 이동하는 정도를 분석한다.

---

## 10.2 Upper Body Lean

어깨 중심과 골반 중심의 관계를 이용하여 상체 전방 기울기를 계산한다.

---

## 10.3 Prolonged Sitting / Work Duration

사용자가 얼마나 오래 작업했는지를 측정한다.

---

# 11. 카메라 환경

초기 버전에서는 자유로운 카메라 위치를 지원하지 않는다.

**고정된 책상 작업 환경을 가정한다.**

권장:

```text
사용자
  │
  │
  │
Camera
```

측면 또는 측면에 가까운 각도에서 상체가 안정적으로 보이도록 한다.

이유:

- Forward Head 측정이 쉬움
- 상체 기울기 계산이 쉬움
- 자세 분석의 변수 감소
- 개발 및 테스트가 쉬움

---

# 12. 사용자 Calibration

시간이 허용된다면 초기 사용 시 calibration을 구현한다.

예:

```text
사용자에게 바른 자세를 취하도록 요청
          ↓
10~30초 동안 landmark 수집
          ↓
사용자 baseline 계산
          ↓
현재 자세와 baseline 비교
```

목표는 모든 사람에게 동일한 절대 임계값을 적용하는 것이 아니라 **개인별 기준값을 활용하는 것**이다.

단, calibration 때문에 MVP 일정이 지연된다면 후순위로 미룬다.

---

# 13. 자세 상태 판정

자세 상태는 최소 다음 단계로 구성한다.

```text
GOOD
WARNING
BAD
```

예:

```text
GOOD
 ↓
일정 시간 동안 기준 초과
 ↓
WARNING
 ↓
지속적으로 기준 초과
 ↓
BAD
```

1~2 프레임의 이상값으로 BAD가 되면 안 된다.

---

# 14. 상태 지속성

반드시 시간 조건을 사용한다.

잘못된 예:

```python
if bad_posture:
    alert()
```

권장:

```text
bad posture detected
        ↓
30 seconds
        ↓
WARNING
        ↓
several minutes 지속
        ↓
BAD / intervention
```

환경 데이터 역시 동일하다.

```text
CO₂ > threshold
```

만으로 즉시 환기 알림을 발생시키지 않는다.

일정 시간 지속 여부를 확인한다.

---

# 15. 작업시간 측정

사용자가 시스템 앞에서 작업을 시작하면 work session을 생성한다.

예:

```text
SESSION START
    ↓
Posture Tracking
    ↓
Environment Tracking
    ↓
Session Statistics
    ↓
SESSION END
```

저장할 수 있는 정보:

```text
session_start
session_end
total_work_time
bad_posture_duration
warning_posture_duration
average_co2
max_co2
average_temperature
```

---

# 16. 통합 분석 엔진

이 프로젝트에서 가장 중요한 모듈이다.

예:

```text
Environment State
+
Posture State
+
Work Duration
+
Historical Trend
        ↓
Context Engine
```

예를 들어:

```text
CO₂ = HIGH
Posture = BAD
Work Duration = 110 min
Bad Posture Duration = 15 min
```

이면:

```text
Combined State
= ENVIRONMENT_AND_POSTURE_WARNING
```

등으로 판정한다.

---

# 17. 단순 데이터 병렬 표시를 피한다

다음은 충분한 통합이 아니다.

```text
CO₂: 1500 ppm
Posture: BAD
```

이것만 보여주는 것은 단순 대시보드다.

다음처럼 상황을 해석해야 한다.

```text
장시간 작업 중
+
자세 악화 지속
+
CO₂ 상승
        ↓
복합적인 작업환경 개선 필요
```

---

# 18. 시간적 변화 분석

현재값뿐만 아니라 변화 추세를 고려한다.

예:

```text
10:00
CO₂ 700
Posture GOOD

10:30
CO₂ 900
Posture GOOD

11:00
CO₂ 1200
Posture WARNING

11:30
CO₂ 1500
Posture BAD
```

이 경우 단순히 현재 상태만 보여주는 것이 아니라:

```text
Environment Trend: WORSENING
Posture Trend: WORSENING
```

과 같이 처리할 수 있다.

시간이 허용되면 이 기능을 구현한다.

---

# 19. LLM의 역할

LLM은 다음 목적으로만 사용한다.

## 적절한 역할

- 자연어 피드백 생성
- 여러 상태를 자연어로 요약
- 사용자에게 이해하기 쉬운 행동 권고 작성
- 하루 작업 기록 요약

---

## 부적절한 역할

- 카메라 영상을 직접 분석
- CO₂ 수치의 원시 판단
- 자세 landmark 계산
- 실시간 자세 판정
- 의료적 진단
- 건강 상태 진단

---

# 20. LLM 입력

LLM에 원본 카메라 영상을 보내지 않는다.

다음처럼 구조화된 데이터를 전달한다.

```json
{
  "work_duration_min": 112,
  "temperature": 27.1,
  "humidity": 64,
  "co2": 1450,
  "illuminance": 280,
  "posture_state": "BAD",
  "forward_head": true,
  "upper_body_lean": true,
  "bad_posture_duration_min": 18,
  "environment_state": "WARNING"
}
```

LLM은 이 데이터를 자연어 피드백으로 변환한다.

---

# 21. LLM 호출 빈도

실시간 호출하지 않는다.

잘못된 구조:

```text
30 FPS Camera
 ↓
30 LLM API calls / second
```

올바른 구조:

```text
Camera
 ↓
Local Pose Analysis
 ↓
Context Engine
 ↓
Important Event
 ↓
LLM API
```

예를 들어 다음 이벤트에서 호출한다.

- 복합 경고 상태 진입
- 장시간 작업 종료
- 사용자가 리포트 요청
- 일정 시간마다 요약 생성

---

# 22. LLM 출력 제한

LLM이 의학적인 진단이나 과도한 주장을 하지 않도록 한다.

예:

좋은 출력:

> "최근 장시간 작업과 상체 전방 기울기가 지속되고 있습니다. 잠시 자세를 바로잡고 휴식하는 것을 권장합니다."

피해야 할 출력:

> "현재 거북목 증후군이 발생했습니다."

> "척추에 손상이 발생할 수 있습니다."

> "이 자세는 질병을 유발합니다."

본 프로젝트는 의료기기가 아니다.

---

# 23. 개인정보 보호

카메라 영상은 기본적으로 저장하지 않는다.

권장 데이터 흐름:

```text
Camera
 ↓
Local MediaPipe
 ↓
Pose Landmarks / Features
 ↓
Original frame discarded
```

서버에는 필요한 분석 데이터만 저장한다.

예:

```json
{
  "timestamp": "...",
  "posture_score": 0.72,
  "forward_head": true,
  "lean_angle": 18.2,
  "posture_state": "WARNING"
}
```

원본 얼굴 이미지나 원본 영상 저장은 구현하지 않는다.

---

# 24. Database 설계 원칙

초기에는 단순한 구조를 사용한다.

예상 테이블:

```text
sensor_readings
----------------
id
timestamp
temperature
humidity
co2
illuminance
```

```text
posture_readings
----------------
id
timestamp
posture_state
posture_score
forward_head
lean_angle
```

```text
work_sessions
----------------
id
start_time
end_time
duration
```

필요성이 확인되기 전까지 테이블을 과도하게 분리하지 않는다.

---

# 25. API 설계 예시

## Sensor

```http
POST /api/sensors
```

ESP32가 데이터를 전송한다.

---

## Current Environment

```http
GET /api/environment/current
```

---

## Environment History

```http
GET /api/environment/history
```

---

## Current Posture

```http
GET /api/posture/current
```

---

## Posture History

```http
GET /api/posture/history
```

---

## Context

```http
GET /api/context/current
```

현재 통합 상태를 반환한다.

---

## Coaching

```http
POST /api/coaching
```

필요할 때 LLM을 호출한다.

---

# 26. Frontend 화면 구성

MVP에서는 하나의 메인 Dashboard로 시작한다.

예:

```text
┌──────────────────────────────────────┐
│       PERSONAL WORK ASSISTANT        │
├──────────────────────────────────────┤
│                                      │
│ Environment                          │
│                                      │
│ Temperature     25.4 °C              │
│ Humidity        52 %                 │
│ CO₂             980 ppm              │
│ Illuminance     420 lux               │
│                                      │
├──────────────────────────────────────┤
│                                      │
│ Posture                              │
│                                      │
│ ● GOOD                               │
│ Forward Head       Normal            │
│ Upper Body Lean   8°                 │
│                                      │
├──────────────────────────────────────┤
│                                      │
│ Work Time        01:23:15            │
│                                      │
├──────────────────────────────────────┤
│                                      │
│ AI COACHING                          │
│                                      │
│ 현재 환경은 양호합니다.              │
│ 현재 자세도 안정적으로 유지되고       │
│ 있습니다.                            │
│                                      │
└──────────────────────────────────────┘
```

---

# 27. Dashboard에서 반드시 보여줄 것

MVP:

- 현재 온도
- 현재 습도
- 현재 CO₂
- 현재 조도
- 현재 자세 상태
- 자세 주요 지표
- 작업 시간
- 통합 상태
- 현재 피드백

시간이 남으면:

- 환경 그래프
- 자세 그래프
- 시간별 통계
- 오늘의 요약

---

# 28. 스마트 미러에 대한 원칙

실제 스마트 미러는 MVP가 아니다.

초기에는 노트북 모니터를 사용한다.

```text
Laptop
+
Web Dashboard
=
Virtual Smart Mirror
```

핵심 기능이 안정적으로 구현된 후에만 실제 디스플레이/거울 제작을 고려한다.

스마트 미러 제작 때문에 핵심 소프트웨어 개발 일정이 지연되어서는 안 된다.

---

# 29. Raspberry Pi 사용 원칙

초기 개발에는 사용하지 않는다.

개발 환경:

```text
Laptop
 ├── Backend
 ├── MediaPipe
 ├── Frontend
 └── Camera
```

ESP32만 네트워크로 연결한다.

최종 단계에서 독립형 장치가 필요한 경우에만 Raspberry Pi를 검토한다.

---

# 30. 개발 순서

반드시 다음 순서를 우선 고려한다.

## Phase 1 — Sensor

```text
ESP32
 ↓
Sensor values
```

목표:

센서값을 안정적으로 읽는다.

---

## Phase 2 — IoT

```text
ESP32
 ↓ Wi-Fi
FastAPI
```

목표:

서버가 센서 데이터를 받는다.

---

## Phase 3 — Database

```text
FastAPI
 ↓
SQLite
```

목표:

시간별 데이터를 저장한다.

---

## Phase 4 — Dashboard

```text
SQLite
 ↓
FastAPI
 ↓
Frontend
```

목표:

현재값과 과거값을 확인한다.

---

## Phase 5 — Computer Vision

```text
Camera
 ↓
MediaPipe
 ↓
Landmarks
```

목표:

실시간 landmark 추출.

---

## Phase 6 — Posture Analyzer

```text
Landmarks
 ↓
Feature Extraction
 ↓
Posture State
```

목표:

GOOD / WARNING / BAD 판정.

---

## Phase 7 — Context Engine

```text
Environment
+
Posture
+
Work Time
 ↓
Combined State
```

목표:

프로젝트의 핵심 기능 구현.

---

## Phase 8 — LLM

```text
Combined State
 ↓
LLM
 ↓
Natural Language Feedback
```

LLM은 핵심 기능이 완성된 이후 추가한다.

---

## Phase 9 — Demo

발표용 UI와 시연 시나리오를 구현한다.

---

# 31. 개발 중 우선순위 규칙

새로운 기능을 추가하기 전에 다음 질문을 한다.

1. 핵심 문제 해결에 필요한가?
2. 발표 시 실제로 보여줄 가치가 있는가?
3. 기존 기능보다 우선순위가 높은가?
4. 개발 난이도 대비 효과가 높은가?
5. 2개월 일정에 위험을 추가하지 않는가?

하나라도 불확실하면 우선 기능을 추가하지 않는다.

---

# 32. 구현 시 하지 말아야 할 것

## 하지 않는다

- 기능을 임의로 크게 확장하지 않는다.
- 필요하지 않은 라이브러리를 추가하지 않는다.
- 필요하지 않은 서버 인프라를 추가하지 않는다.
- 처음부터 Raspberry Pi를 요구하지 않는다.
- 카메라 영상을 서버로 전송하지 않는다.
- LLM을 실시간 loop에 넣지 않는다.
- 자세를 의료적으로 진단하지 않는다.
- 센서 하나의 순간값만으로 경고하지 않는다.
- 모든 사람에게 동일한 자세 기준을 의료적 기준처럼 사용하지 않는다.
- 핵심 기능이 완성되기 전에 UI 장식에 많은 시간을 사용하지 않는다.

---

# 33. 코드 품질 원칙

프로젝트 코드는 학부 프로젝트이지만 실제 소프트웨어 프로젝트처럼 구성한다.

권장 구조:

```text
project/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── models/
│   │   ├── services/
│   │   ├── analysis/
│   │   ├── database/
│   │   └── main.py
│   │
│   └── tests/
│
├── frontend/
│
├── esp32/
│
├── docs/
│
├── scripts/
│
├── .env.example
├── README.md
└── PROJECT_GUIDE.md
```

프로젝트가 실제로 필요로 하는 구조에 따라 조정할 수 있다.

---

# 34. 환경변수

API key 등의 민감한 정보는 코드에 직접 작성하지 않는다.

예:

```text
.env
```

사용.

Git에 `.env`가 올라가지 않도록 `.gitignore`에 추가한다.

예:

```text
.env
__pycache__/
node_modules/
*.db
```

---

# 35. 테스트 원칙

각 핵심 기능은 가능한 한 독립적으로 테스트한다.

## Sensor Test

센서값 정상 수신 여부.

## API Test

ESP32 데이터 POST 정상 여부.

## Database Test

저장/조회 정상 여부.

## Pose Test

landmark 추출 정상 여부.

## Posture Test

가상의 landmark 입력에 대한 판정.

## Context Test

환경 + 자세 상태 결합 테스트.

## LLM Test

구조화된 context 입력에 대한 자연어 출력 테스트.

---

# 36. Hardware 개발 원칙

하드웨어를 연결할 때 반드시 다음 순서로 테스트한다.

```text
ESP32
 ↓
센서 1개
 ↓
정상 동작 확인
 ↓
센서 추가
 ↓
정상 동작 확인
 ↓
Wi-Fi 추가
 ↓
서버 연결
```

모든 센서를 한 번에 연결하고 문제가 발생했을 때 원인을 찾는 방식은 피한다.

---

# 37. Hardware 문제 발생 시 디버깅 원칙

문제를 다음 단계로 분리한다.

```text
1. Power
2. Wiring
3. Sensor
4. ESP32 Code
5. Serial Communication
6. Wi-Fi
7. HTTP
8. Backend
9. Database
10. Frontend
```

한 번에 여러 계층을 수정하지 않는다.

---

# 38. 발표용 Demo Mode

실제 발표에서 센서값이 원하는 속도로 변화하지 않을 수 있으므로 Demo Mode를 지원할 수 있다.

예:

```text
Normal
 ↓
Environment Worsening
 ↓
Posture Warning
 ↓
Combined Alert
 ↓
Recovery
```

Demo Mode는 실제 센서 데이터를 대체하는 것이 아니라 **발표용 시나리오 재현 기능**이다.

실제 센서 모드와 명확하게 분리한다.

---

# 39. 발표 시나리오

최종 발표에서 다음 시나리오를 목표로 한다.

## Step 1

사용자가 정상적으로 앉는다.

```text
POSTURE
GOOD

CO₂
Normal
```

---

## Step 2

사용자가 일부러 상체를 앞으로 숙인다.

```text
POSTURE
WARNING
```

---

## Step 3

나쁜 자세가 일정 시간 지속된다.

```text
POSTURE
BAD
```

---

## Step 4

환경 상태도 나빠진다.

```text
CO₂
HIGH

Temperature
HIGH
```

---

## Step 5

통합 분석 결과가 나타난다.

```text
현재 장시간 작업 중이며
자세가 지속적으로 앞으로 기울어지고 있습니다.

동시에 실내 CO₂ 농도도 상승하고 있습니다.

자세를 바로잡고 환기를 권장합니다.
```

이 시나리오가 프로젝트의 핵심을 가장 명확하게 보여준다.

---

# 40. 의료적 표현 금지

이 시스템은 의료기기가 아니다.

다음 표현을 사용하지 않는다.

```text
거북목을 진단합니다.
척추 질환을 진단합니다.
척추에 손상이 발생했습니다.
질병을 예방합니다.
```

대신:

```text
머리의 전방 이동이 증가했습니다.
상체 전방 기울기가 지속되고 있습니다.
자세 개선이 필요할 수 있습니다.
휴식을 권장합니다.
```

등의 표현을 사용한다.

---

# 41. 프로젝트 차별화의 핵심

다음 기능들은 단독으로는 차별성이 낮다.

```text
ESP32 IoT
+
CO₂ Sensor
+
Web Dashboard
+
MediaPipe
+
AI Posture Detection
+
LLM
+
Smart Mirror
```

차별화는 다음 구조에서 만들어야 한다.

```text
Environment
+
Posture
+
Work Duration
+
Temporal Trend
        ↓
Context-aware Analysis
        ↓
Actionable Feedback
```

즉:

> **데이터를 수집하는 시스템이 아니라 데이터를 종합하여 사용자의 행동을 유도하는 시스템**

을 목표로 한다.

---

# 42. 2개월 프로젝트의 최종 목표

최종 목표는 다음과 같다.

```text
[ESP32]
온도 / 습도 / CO₂ / 조도
          │
          ↓
       Wi-Fi
          │
          ↓
      [Backend]
          │
          ↓
       [Database]


[Webcam]
    │
    ↓
[MediaPipe]
    │
    ↓
[Posture Analyzer]


Environment
     +
Posture
     +
Work Duration
     +
Trend
     ↓
[Context Engine]
     ↓
[Rule Engine]
     ↓
[Feedback]
     │
     ├── Dashboard
     │
     └── Optional LLM
```

---

# 43. 개발 우선순위

항상 다음 우선순위를 유지한다.

```text
P0
핵심 기능
│
├── ESP32
├── Sensors
├── Backend
├── Database
├── MediaPipe
├── Posture Analysis
└── Context Engine

P1
사용자 경험
│
├── Dashboard
├── Charts
├── Alerts
└── Calibration

P2
AI Enhancement
│
├── LLM Coaching
└── Daily Summary

P3
Hardware Enhancement
│
├── Raspberry Pi
├── External Display
└── Smart Mirror
```

P0가 안정적으로 동작하지 않는 상태에서 P2/P3를 개발하지 않는다.

---

# 44. Claude Code 작업 원칙

Claude Code는 구현 전에 현재 프로젝트 구조와 기존 코드를 먼저 확인한다.

새로운 파일이나 라이브러리를 추가하기 전에:

1. 기존 구현 확인
2. 기존 구조 확인
3. 중복 구현 여부 확인
4. 현재 아키텍처와의 호환성 확인
5. 필요한 경우 최소한의 변경만 수행

한다.

기존 코드를 무조건 재작성하지 않는다.

---

# 45. Claude Code가 의사결정을 해야 할 때

기술 선택지가 여러 개라면 다음 기준으로 결정한다.

우선순위:

```text
1. 프로젝트 핵심 기능과의 관련성
2. 구현 안정성
3. 개발 난이도
4. 디버깅 용이성
5. 유지보수성
6. 비용
7. 최신 기술 여부
```

단순히 "더 최신인 기술"을 선택하지 않는다.

---

# 46. Claude Code에게 요구하는 개발 방식

각 작업은 가능한 한 작은 단위로 수행한다.

나쁜 방식:

> 전체 프로젝트를 한 번에 만들어라.

좋은 방식:

```text
1. ESP32에서 DHT22 값을 읽는다.
2. 정상 동작을 확인한다.
3. BH1750을 추가한다.
4. 정상 동작을 확인한다.
5. CO₂ 센서를 추가한다.
6. Wi-Fi 연결을 구현한다.
7. API 서버를 구현한다.
...
```

각 단계가 실제로 동작하는 것을 확인한 뒤 다음 단계로 넘어간다.

---

# 47. 문제가 발생했을 때의 원칙

문제가 발생하면 임시방편으로 복잡성을 추가하지 않는다.

예:

```text
문제 발생
 ↓
원인 파악
 ↓
최소 수정
 ↓
테스트
 ↓
다음 단계
```

특히 다음과 같은 방식은 피한다.

```text
문제 발생
 ↓
라이브러리 5개 추가
 ↓
설정 20개 변경
 ↓
문제 해결 여부 불명
```

---

# 48. 최종적으로 유지해야 하는 프로젝트 철학

이 프로젝트는 다음의 세 가지 시스템을 만드는 것이 아니다.

```text
환경 측정기
+
자세 측정기
+
LLM 챗봇
```

다음 시스템을 만드는 것이다.

```text
           Personal Work Context
                    │
       ┌────────────┼────────────┐
       ↓            ↓            ↓
   Environment    Posture     Work Time
       │            │            │
       └────────────┼────────────┘
                    ↓
             Context Analysis
                    ↓
             Actionable Advice
                    ↓
                  User
```

---

# 49. 기능 추가 시 최종 판단 기준

새 기능을 추가하기 전에 다음 질문에 답한다.

> 이 기능이 "사용자의 작업 상황을 이해하고 적절한 행동을 유도한다"는 핵심 목표에 직접적으로 기여하는가?

### YES

구현을 검토한다.

### NO

기능 추가를 보류한다.

---

# 50. 최종 개발 목표

최종적으로 사용자가 시스템 앞에서 장시간 작업하면:

```text
환경
   ↓
센서가 측정

자세
   ↓
카메라가 측정

시간
   ↓
작업 세션에서 측정

        ↓

통합 분석

        ↓

"현재 사용자의 작업 상황에서
무엇을 개선해야 하는가?"

        ↓

Dashboard / Alert / Optional LLM
```

이라는 흐름이 자연스럽게 동작해야 한다.

**완성도 높은 핵심 기능을 먼저 완성하고, 스마트 미러·Raspberry Pi·추가 AI 기능은 마지막에 고려한다.**

프로젝트의 성공 기준은 기능의 개수가 아니라 **하나의 완성된 사용자 시나리오가 처음부터 끝까지 안정적으로 동작하는 것**이다.
