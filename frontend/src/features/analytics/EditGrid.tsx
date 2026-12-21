import ReactGridLayout, { useContainerWidth } from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import type { ReactNode } from 'react';
import type { Placed } from '@/api/analytics';
import { COLUMNS } from './layout';

export const ROW_HEIGHT = 72;
export const GAP = 16;

/** The dashboard while its cards are dragged and resized (only loaded when someone edits). */
export default function EditGrid({
  layout,
  onChange,
  children,
}: {
  layout: Placed[];
  onChange: (next: Placed[]) => void;
  children: (item: Placed) => ReactNode;
}) {
  const { width, containerRef, mounted } = useContainerWidth();
  return (
    <div ref={containerRef} className="dash-edit">
      {mounted && (
        <ReactGridLayout
          width={width}
          layout={layout.map((x) => ({
            i: x.code,
            x: x.x,
            y: x.y,
            w: x.w,
            h: x.h,
            minH: 2,
            minW: 2,
          }))}
          gridConfig={{
            cols: COLUMNS,
            rowHeight: ROW_HEIGHT,
            margin: [GAP, GAP],
            containerPadding: [0, 0],
          }}
          dragConfig={{ handle: '.widget-head' }}
          onLayoutChange={(next) =>
            onChange(
              next.map((x) => ({ code: x.i, x: x.x, y: x.y, w: x.w, h: x.h, hidden: false })),
            )
          }
        >
          {layout.map((item) => (
            <div key={item.code} data-card={item.code}>
              {children(item)}
            </div>
          ))}
        </ReactGridLayout>
      )}
    </div>
  );
}
