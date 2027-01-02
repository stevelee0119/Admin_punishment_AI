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

/** 받기 시작할 때까지 기다릴 시간. 큰 것은 이 PC가 받을 날을 한 번 정해 기억한다(껐다 켜도 같은 날). */
export function waitFor({ key, total }, { random, clock, store }) {
  if (total < SMALL) return random() * SMALL_SPREAD;
  let { turn } = store.get();
  if (turn?.key !== key) {
    const days = Math.min(Math.ceil(total / PER_DAY), MAX_DAYS);
    turn = { key, at: clock.now() + Math.floor(random() * days) * DAY };
    store.set({ turn });
  }
  return Math.max(0, turn.at - clock.now()) + random() * BIG_SPREAD;
}
