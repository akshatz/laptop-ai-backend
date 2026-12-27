declare module 'plotly.js-basic-dist' {
  const plotly: {
    react: (el: HTMLElement, data: object[], layout: object, config: object) => Promise<unknown>;
    purge: (el: HTMLElement) => void;
  };
  export default plotly;
}
