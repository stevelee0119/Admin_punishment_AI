import { Component, type ReactNode } from 'react';
import { reportError } from '../lib/clientError';

type Props = { children: ReactNode; /** 바뀌면 오류 화면을 걷는다(다른 메뉴로 옮겼을 때) */ resetKey?: string; /** 메뉴까지 멈춘 경우 화면 전체를 쓴다 */ full?: boolean };

/** 화면을 그리다 오류가 나도 빈 창으로 남지 않게 한다(2026-12-17 점검): 무슨 일인지와 다음에 할 일을 보인다. */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  componentDidCatch(err: unknown) { reportError('render', err); }

  componentDidUpdate(prev: Props) {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    const card = (
      <div className="card" role="alert" style={{ width: 'min(460px, 100%)', display: 'flex', flexDirection: 'column', gap: 8 }}>
        <b>이 화면을 보여 주는 중에 문제가 생겼어요.</b>
        <p className="nt">이미 저장된 사건 내용은 그대로 있어요. 아직 보내지 않은 글은 다시 입력해야 할 수 있어요.
          ‘다시 시도’를 눌러도 같으면 화면을 새로 불러와 주세요.</p>
        <p className="nt">계속되면 ‘설정 › AI·PC 사양’의 ‘진단 정보’를 저장해 담당자에게 전해 주세요.</p>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn pri" onClick={() => this.setState({ failed: false })}>다시 시도</button>
          <button type="button" className="btn" onClick={() => window.location.reload()}>화면 새로 불러오기</button>
        </div>
      </div>
    );
    return this.props.full
      ? <div className="cc" style={{ height: '100vh' }}>{card}</div>
      : <main className="mn"><div className="cc" style={{ height: '100%' }}>{card}</div></main>;
  }
}
