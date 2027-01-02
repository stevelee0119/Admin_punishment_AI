// 여러 PC가 한꺼번에 몰리지 않게 나누어 받는다. 전제(2027-01-02 사용자 결정): PC 약 200대, 가장 낮은 사양(서버 100Mbps, 부대 회선 10Mbps로 봄).
// 모의 계산: 250MB를 200대가 이렇게 받으면 서버 회선의 70%까지만 쓴다(30분에 나누던 때는 한 시간 넘게 꽉 참).
const MIN = 60_000;
const DAY = 24 * 60 * MIN;
const SMALL = 10_000_000;      // 이보다 작은 것(자료)은 30분 안에
const SMALL_SPREAD = 30 * MIN;
const BIG_SPREAD = 4 * 60 * MIN;
const PER_DAY = 300_000_000;   // 이만큼마다 하루씩 더 나눈다
const MAX_DAYS = 20;

/** 뒤에서 받는 속도 상한(초당 비트): 부대 회선을 독차지하지 않게. 사용자가 '지금 확인'을 누르면 상한이 없다. */
export const SPEED = 5_000_000;

const LATE = 10 * MIN;         // 정한 때가 지난 뒤 켰으면 이 안에(아침에 함께 켜는 PC가 한순간에 몰리지 않을 만큼만)
const BUSY_MIN = 5 * MIN;

/** 받기 시작할 때까지 기다릴 시간. 이 PC가 받을 때를 판마다 한 번만 정해 기억한다 — 켤 때마다 다시 뽑으면 하루에 잠깐 켜는 PC는 몇 주씩 못 받는다. */
export function waitFor({ key, total }, { random, clock, store }) {
  let { turn } = store.get();
  if (turn?.key !== key) {
    const days = Math.min(Math.ceil(total / PER_DAY), MAX_DAYS);
    const spread = total < SMALL ? random() * SMALL_SPREAD : Math.floor(random() * days) * DAY + random() * BIG_SPREAD;
    turn = { key, at: clock.now() + spread };
    store.set({ turn });
  }
  const left = turn.at - clock.now();
  return left > 0 ? left : random() * LATE;
}

/** 서버가 바쁘다고(429·503) 답했을 때 다시 물을 때까지. 서버가 적은 시간(Retry-After 초)을 지키되, 하루보다 길게는 믿지 않는다. */
export function busyWait(header, random) {
  const said = Number.parseInt(header ?? '', 10) * 1000;
  return Math.min(Math.max(Number.isFinite(said) ? said : 60 * MIN, BUSY_MIN), DAY) + random() * LATE;
}
