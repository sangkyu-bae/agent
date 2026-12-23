// ma-shadow-review §5 — 미진입 사유 카드 안 '판단 장치' 표.
// shadow(기록만) 장치마다 기록·해당·추가 차단·오류를 같은 기간·필터로 보여 준다. 권장 문구는 없다.
import {
  MACRO_MODE_LABELS,
  RECALL_MODE_LABELS,
  SHADOW_DEVICE_LABELS,
  SHADOW_HIT_LABELS,
  type ShadowDevice,
} from '@/types/marketAnalysis';
import { Table, Td, Th } from './parts';

const modeLabel = (d: ShadowDevice) => {
  if (d.mode === 'always') return '항상';
  const labels = d.kind === 'recall' ? RECALL_MODE_LABELS : MACRO_MODE_LABELS;
  return labels[d.mode] ?? d.mode;
};

const hitCell = (d: ShadowDevice) => {
  if (d.records === 0) return '-';
  const pct = Math.round((d.hits / d.records) * 100);
  const cell = `${SHADOW_HIT_LABELS[d.kind] ?? '해당'} ${d.hits} (${pct}%)`;
  // Analysis G-3 — F2 는 서버만 미달로 본 수도 같이
  const fail = d.detail.server_fail;
  if (d.kind === 'f2' && fail !== undefined) return `${cell} · 서버 fail ${fail}`;
  // ma-server-f1-f3 §5 — F1·F3 는 항목별 서버 fail 수
  if (d.kind === 'f13' && d.detail.f1_fail !== undefined) {
    return `${cell} · 서버 fail F1 ${d.detail.f1_fail}·F3 ${d.detail.f3_fail ?? 0}`;
  }
  // ma-position-sizing §5.1 — 축소 사유별 수
  if (d.kind === 'sizing' && d.detail.regime_weak !== undefined) {
    return `${cell} · 약세 ${d.detail.regime_weak}·경계 점수 ${d.detail.score_boundary ?? 0}`;
  }
  // ma-missing-price-levels §5.4 — 채운 값이 가격 조건을 통과하는 수
  if (d.kind === 'levels' && d.detail.price_ok !== undefined) {
    return `${cell} · 가격 조건 통과 ${d.detail.price_ok}`;
  }
  return cell;
};

const DeviceTable = ({ devices }: { devices: ShadowDevice[] | undefined }) => {
  if (!devices?.length) return null;
  return (
    <div className="space-y-1">
      {/* Analysis G-1 — 표 제목 */}
      <p className="text-xs font-medium text-fg-muted">판단 장치 (기록으로 본 전환 영향)</p>
      <Table label="판단 장치">
        <thead>
          <tr>
            <Th>판단 장치</Th>
            <Th>모드</Th>
            <Th right>기록</Th>
            <Th>해당</Th>
            <Th right>추가 차단</Th>
            <Th right>오류</Th>
          </tr>
        </thead>
        <tbody>
          {devices.map((d) => (
            <tr key={d.id}>
              <Td>
                {SHADOW_DEVICE_LABELS[d.id] ?? d.id}
                {d.sample_short && (
                  <span className="ml-1 text-xs text-fg-subtle">
                    · <span>표본 부족</span>
                  </span>
                )}
              </Td>
              <Td>{modeLabel(d)}</Td>
              <Td right>{d.records}</Td>
              <Td>{hitCell(d)}</Td>
              <Td right>{d.extra === null ? '-' : d.extra}</Td>
              <Td right>{d.errors}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <p className="text-xs text-fg-subtle">
        추가 차단 = 막힘 대상이면서 실제 게이트는 통과한 판단 — 켜면 새로 막힙니다. F2 는 켜면 새로 fail, 브리프 보정은 켜면 새로 막힘. 진입 비중 축소의 축소 = 켜면 1슬롯보다 작게 진입하는 판단. 표본 20건 미만은 표본 부족.
      </p>
    </div>
  );
};

export default DeviceTable;
