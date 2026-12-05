// The mark of Glaise: three layers of clay, worn by water. One source for the logo drawn in
// the page (`BrandMark.svelte`), which takes its colours from the palette, and for the icon of
// the browser tab, which is built again when the palette changes.

/** The square of the drawing that holds the three layers with a small margin. */
export const MARK_VIEW_BOX = '84 102 1073 1073';

/** The three layers, from the top one to the bottom one. */
export const MARK_LAYERS = [
  'M 674.02 164.57 C 698.06 163.99 723.48 165.66 746.01 169.28 C 768.54 172.90 788.18 178.47 805.88 186.21 C 841.29 201.69 868.93 225.86 892.56 253.67 C 916.19 281.49 935.79 312.94 954.36 345.80 C 963.65 362.22 972.67 379.00 980.81 396.34 C 985.15 405.59 989.23 414.99 994.06 425.28 C 995.27 427.85 996.53 430.47 997.50 432.87 C 998.47 435.26 999.16 437.41 999.27 439.05 C 999.44 441.50 998.30 442.78 996.19 443.13 C 990.56 444.06 978.06 438.40 965.94 434.76 C 955.33 431.58 945.00 429.95 934.28 429.05 C 911.31 427.11 886.52 428.54 863.55 431.59 C 817.62 437.67 778.96 450.22 741.93 464.43 C 669.10 492.38 602.57 526.75 521.76 547.35 C 501.21 552.59 479.74 556.94 456.10 558.84 C 432.46 560.75 406.65 560.20 383.29 557.46 C 336.58 551.98 299.72 537.70 264.45 522.19 C 246.82 514.43 229.59 506.36 211.61 497.29 C 202.02 492.45 192.22 487.33 189.71 479.54 C 187.51 472.72 190.90 463.87 195.44 456.24 C 205.17 439.91 220.21 429.24 238.89 422.20 C 257.57 415.16 279.87 411.76 298.18 404.40 C 334.79 389.67 355.41 359.13 376.85 329.15 C 398.29 299.18 420.56 269.78 448.04 246.03 C 475.51 222.29 508.19 204.20 545.80 190.06 C 583.41 175.92 625.95 165.73 674.02 164.57 Z',
  'M 892.94 482.95 C 923.01 481.05 955.97 482.76 982.21 489.89 C 1008.46 497.03 1027.99 509.60 1045.12 524.90 C 1079.37 555.48 1103.99 596.94 1119.63 646.57 C 1127.45 671.39 1133.02 698.24 1135.81 728.00 C 1136.55 735.94 1137.09 744.08 1137.34 753.51 C 1137.58 762.94 1137.53 773.67 1135.96 778.45 C 1134.39 783.23 1131.30 782.07 1127.10 779.18 C 1123.94 777.02 1120.16 773.88 1116.29 770.89 C 1077.62 740.96 1030.53 725.33 971.22 718.76 C 941.57 715.48 908.86 714.46 878.71 716.60 C 848.56 718.74 820.97 724.04 794.62 730.56 C 741.91 743.60 694.14 761.53 647.28 779.70 C 600.41 797.87 554.44 816.28 502.22 830.22 C 451.74 843.70 395.41 853.00 335.98 851.61 C 305.23 850.89 273.66 847.31 246.73 840.81 C 219.80 834.30 197.51 824.87 175.94 814.45 C 154.37 804.03 133.50 792.63 120.57 771.81 C 107.64 751.00 102.65 720.77 104.39 691.61 C 106.13 662.44 114.61 634.34 124.47 611.69 C 129.73 599.61 135.38 589.08 141.78 578.33 C 147.37 568.92 153.54 559.34 159.85 549.29 C 163.46 543.54 167.11 537.64 171.62 536.17 C 176.13 534.70 181.50 537.67 186.75 540.98 C 195.92 546.76 204.70 553.58 213.94 559.81 C 233.73 573.15 255.63 583.75 278.29 593.58 C 300.95 603.41 324.36 612.47 352.44 617.53 C 380.53 622.59 413.28 623.65 443.37 621.53 C 503.55 617.29 553.08 600.30 600.01 581.79 C 646.95 563.27 691.28 543.22 737.75 524.09 C 784.21 504.96 832.80 486.75 892.94 482.95 Z',
  'M 889.86 779.01 C 916.92 777.54 945.73 778.03 971.22 781.73 C 996.70 785.42 1018.85 792.32 1039.90 800.35 C 1051.13 804.64 1062.06 809.25 1072.13 814.01 C 1080.95 818.18 1089.13 822.47 1097.04 828.81 C 1106.09 836.05 1114.81 845.97 1116.24 856.39 C 1117.49 865.50 1113.17 874.99 1108.56 884.15 C 1069.11 962.68 1009.12 1016.95 930.42 1053.25 C 851.71 1089.55 754.29 1107.88 643.60 1112.89 C 588.26 1115.39 529.59 1114.57 476.61 1109.32 C 425.40 1104.25 379.49 1095.04 338.41 1080.58 C 253.43 1050.68 189.12 998.31 154.97 918.24 C 150.41 907.57 146.40 896.40 142.45 883.46 C 138.99 872.13 135.58 859.44 139.69 857.92 C 142.03 857.05 146.82 859.82 151.73 862.94 C 156.63 866.06 161.65 869.52 166.87 872.56 C 176.01 877.88 185.78 881.91 195.27 885.74 C 215.61 893.95 234.71 901.29 258.45 906.83 C 282.20 912.38 310.59 916.14 337.99 917.09 C 392.78 919.00 443.57 909.70 489.86 897.56 C 536.15 885.43 577.94 870.47 619.15 854.31 C 701.56 821.98 781.63 784.87 889.86 779.01 Z'
] as const;

/**
 * The colour of each layer for an accent colour: the top one lighter and warmer, the middle one
 * the accent itself, the bottom one darker and towards plum, as in the original drawing.
 */
export function markColours(accent: string): [string, string, string] {
  return [
    `color-mix(in oklab, ${accent} 62%, #ffe7b0)`,
    `color-mix(in oklab, ${accent} 90%, #5a1608)`,
    `color-mix(in oklab, ${accent} 42%, #45102f)`
  ];
}

/** The mark as a standalone SVG document, for the icon of the browser tab. */
export function markSvg(accent: string): string {
  const colours = markColours(accent);
  const layers = MARK_LAYERS.map(
    (d, index) => `<path style="fill:${colours[index]}" d="${d}"/>`
  ).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${MARK_VIEW_BOX}">${layers}</svg>`;
}

/** The address of the icon of the browser tab for an accent colour: the mark, as a data URL. */
export function tabIconHref(accent: string): string {
  return `data:image/svg+xml,${encodeURIComponent(markSvg(accent))}`;
}

/** Points the icon of the browser tab at the mark in the accent colour of the palette. */
export function paintTabIcon(): void {
  const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim();
  const link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (accent && link) link.href = tabIconHref(accent);
}
