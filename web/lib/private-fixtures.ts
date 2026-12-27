/** Private development fixtures require an explicit local opt-in. */
export const PRIVATE_FIXTURES_ENABLED = process.env.NODE_ENV !== 'production'
  && process.env.NEXT_PUBLIC_ENABLE_PRIVATE_FIXTURES === '1';
