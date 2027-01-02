이 프로그램에 함께 들어 있는 글꼴

- 강한육군체 (ROKA Medium, ROKA Bold), Version 1.01
  저작권: Copyright (C) ROKA. All Rights Reserved. ('강한육군'체의 지식재산권은 대한민국 육군에 있음)
  제작: 대한민국 육군·헤움디자인 공동 개발(2020)
  출처: 육군 누리집 '육군 전용서체' https://www.army.mil.kr/army/273/subview.do (무료 내려받기 제공)
  사용 방식: 프로그램 화면 표시용으로만 동봉. 글꼴 파일을 따로 배포·판매하지 않음.
  호환 처리: 화면 엔진(Chromium)의 글꼴 검사기가 원본 파일을 거부해, 글자 모양은 그대로 두고 내부 표 순서를 규격대로 다시 저장하고 규격에 맞지 않는 옛 글자 간격표(kern)와 비표준 표(sfct)를 뺌(2026-12-01).
  참고: 육군 업무용 프로그램에서 육군 전용서체를 사용함.

- 나눔스퀘어 라운드 (NanumSquareRound Regular, Bold), Version 1.000
  저작권: Copyright (c) 2017 NAVER Corporation. All rights reserved. Font designed by Sandoll Communications Inc.
  지식재산권: 모든 나눔스퀘어 서체의 지식재산권은 (주)네이버에 있음. 폰트 파일은 유료로 판매할 수 없음.
  라이선스: SIL Open Font License 1.1 (네이버 나눔글꼴 라이선스). 개인·기업 모두 영리·비영리 목적으로 자유롭게 사용 가능.
  라이선스 전문: licenses\fonts\NanumSquareRound_OFL.txt
  출처: 네이버 나눔스퀘어 시리즈 https://campaign.naver.com/nanumsquare_neo/ (제작·파트너: 네이버 · 산돌)
  사용 방식: 가운데 챗봇 대화 창의 화면 표시용으로만 동봉(사용자 지정 2026-12-12). 원본 TTF를 수정 없이 넣음. 글꼴 파일을 따로 배포·판매하지 않음.

- IBM Plex Sans KR (Regular, Bold)
  저작권: Copyright © 2017 IBM Corp. with Reserved Font Name "Plex"
  라이선스: SIL Open Font License 1.1. 라이선스 전문: licenses\fonts\IBMPlexSansKR_OFL.txt
  출처: IBM Plex https://github.com/IBM/plex (사용자가 준 파일)
  사용 방식: 우측 패널 '할 일'·'근거' 탭 내용의 화면 표시용으로만 동봉(사용자 지정 2026-12-12). 원본 TTF를 수정 없이 넣음. 글꼴 파일을 따로 배포·판매하지 않음.

이 프로그램에 함께 들어 있는 그림

- 상징물 그림(저울·횃불·법전·의사봉과 별 방패), 금색 휘장 그림
  제공: 사용자가 이 프로그램에 쓰도록 제공한 그림(2026-12-06). 만든 곳과 사용 조건은 개발 과정에서 확인하지 않았음(배포 전 제공자 확인 필요).
  사용 방식: 환영·로그인 화면의 상징물, 사이드바 표지, 설치·제거 창의 그림(금색 휘장)으로만 표시. 프로그램에 함께 넣으며 외부에서 내려받지 않음. 그림 파일을 따로 배포·판매하지 않음.
  처리: 배경을 투명하게 하고 화면 크기에 맞춰 줄임(그림 내용은 바꾸지 않음).
- 그 밖의 화면 그림(인사하는 군인·초소 풍경 등)은 이 프로그램을 위해 직접 그린 그림(SVG).

이 프로그램에 함께 들어 있는 AI 모델

- multilingual-e5-base (intfloat), 원본 리비전 d128750597153bb5987e10b1c3493a34e5a4502a
  라이선스: MIT (모델 카드 표기). 출처: https://huggingface.co/intfloat/multilingual-e5-base
  라이선스 전문: licenses\models\e5\SOURCE_LICENSE.txt (모델 폴더 C:\ProgramData\DisciplineAssistant\models\embed-…에도 있음)
  사용 방식: 근거 조문을 의미로 찾는 데만 씀(답 문장을 만들지 않음). 원본 가중치를 GGUF로 바꾸고 Q8_0으로 양자화한 뒤
  다국어 낱말 표에서 한글·영문·숫자·기호·한자 밖의 글자가 든 낱말의 행을 뺌(남긴 값은 바꾸지 않음).

- bge-reranker-v2-m3 (BAAI), 원본 리비전 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e
  라이선스: Apache-2.0 (모델 카드 표기). 출처: https://huggingface.co/BAAI/bge-reranker-v2-m3
  라이선스 전문: licenses\models\rerank\SOURCE_LICENSE.txt (모델 폴더 C:\ProgramData\DisciplineAssistant\models\rerank-…에도 있음)
  사용 방식: 찾은 근거 조문을 질문과 함께 읽어 순서를 다시 매기는 데만 씀(답 문장을 만들지 않음, 조문 글을 바꾸지 않음).
  원본 가중치를 GGUF로 바꾸고 Q5_K_M으로 양자화한 뒤 다국어 낱말 표에서 한글·영문·숫자·기호·한자 밖의 글자가 든 낱말의 행을 뺌
  (남긴 값은 바꾸지 않음).

- A.X 4.0 Light (SK Telecom, skt/A.X-4.0-Light), 원본 리비전 ba21c20ea1b31ded1ec3e2fb432335077dc4be98
  라이선스: Apache-2.0. 출처: https://huggingface.co/skt/A.X-4.0-Light (기반 모델 Qwen 2.5, Alibaba Cloud, Apache-2.0)
  라이선스 전문: licenses\models\ax4\SOURCE_LICENSE.txt (AI 모델 묶음 models\ax4\SOURCE_LICENSE에도 있음)
  사용 방식(2026-12-01 통합): 대화 정보 정리, 답 문장 고르기, 근거 조문을 바탕으로 한 'AI 설명'. 설명에는 '원문 확인 필요'를 표시하고 원문과 강조 문장을 함께 보여 줌.
  원본 가중치를 GGUF로 바꾸고 Q4_K_M으로 양자화함(내용 수정 없음).

그 밖의 소프트웨어

- 백엔드 Python 패키지(llama-cpp-python·llama.cpp 포함): licenses\python-packages.txt (빌드 때 설치된 패키지 정보에서 자동 수집)
- AI 실행 엔진 llama.cpp·ggml(MIT): licenses\native\llama.cpp_LICENSE.txt
- 한국어 형태소 분석기 Kiwi(kiwipiepy·kiwipiepy_model, Apache-2.0, bab2min): 라이선스·고지 원문은 licenses\python-packages.txt에 자동 수집. 출처: https://github.com/bab2min/kiwipiepy
- 암호화 데이터베이스 SQLCipher(BSD): licenses\native\sqlcipher_LICENSE.txt
- 화면 npm 패키지: licenses\npm-packages.txt
- Electron·Chromium: 설치 폴더의 LICENSE.electron.txt, LICENSES.chromium.html
