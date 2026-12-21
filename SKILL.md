---
name: 현상분석
description: "/현상분석 <URL>: 프로젝트 서울(project.seoul.go.kr) 설계공모 결과 페이지의 당선작(1~5등)을 hyeonsang MCP로 수집·분석해 요약 PPT, PDF, HTML 뷰어(PC용 + 아이패드용 단일 파일)를 만든다. 현상설계 당선작 분석, 공모 결과 정리 요청에 사용."
---

# 현상분석 (MCP)

사용자가 프로젝트 서울(`project.seoul.go.kr`) 설계공모 URL(또는 공모 번호 `cpttMstSeq`)을 주면 `hyeonsang` MCP 도구만 사용하여 아래 순서로 분석 보고서를 생성한다.

## 작업 순서

1. **가이드 확인**: `get_analysis_guide`를 호출해 작업 규칙과 `analysis` JSON 스키마를 확인한다.
2. **수집 시작**: `collect_competition(url)`을 호출한다. (공모자료와 당선작 텍스트를 저장하고, 이미지는 백그라운드에서 자동 다운로드를 시작한다.)
3. **지침서 분석**: 이미지가 받아지는 동안 `read_guideline(folder)`로 설계공모지침서를 읽고 공모 목적·개요·실별 프로그램 면적표·설계 주안점을 정리한다.
4. **대상지 이미지 추출**: `view_guideline_pages(folder)`로 위치도·항공사진 페이지를 찾은 뒤 `save_site_image(folder, page, ...)`로 대상지 사진 1~2장을 저장한다.
5. **작품 이미지 확인**: `download_files(folder)`로 이미지 다운로드 완료를 확인한 뒤(남아 있으면 완료될 때까지 대기·재확인), `view_work_images(folder)`로 작품별 메인 이미지와 주요 도면을 확인한다.
6. **보고서 생성**: 지침서·공모 페이지·작품설명·심사평을 근거로 `analysis` JSON을 작성해 `build_report(folder, analysis)`를 호출한다.

## 작성 원칙

- 개요·면적표·사업비 등은 지침서와 공모 페이지에 적힌 사실만 쓰고 지어내지 않는다. (문서끼리 다르면 공모 페이지 개요 우선)
- 채점은 심사평 장단점을 근거로 한 자체 평가이며, 공식 심사 점수가 아님을 명시한다.
- 결과 보고는 한국어로 간결하게 작성하고, 생성된 PPT·PDF·HTML·iPad HTML 파일 경로를 함께 안내한다. 아이패드나 구글 드라이브에서 볼 때는 `_iPad.html` 파일을 열면 된다고 알려 준다.
