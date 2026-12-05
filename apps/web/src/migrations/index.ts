import * as migration_20261205_163701_postgres_baseline from './20261205_163701_postgres_baseline';
import * as migration_20261205_170000_cascade_reader_rows from './20261205_170000_cascade_reader_rows';

export const migrations = [
  {
    up: migration_20261205_163701_postgres_baseline.up,
    down: migration_20261205_163701_postgres_baseline.down,
    name: '20261205_163701_postgres_baseline'
  },
  {
    up: migration_20261205_170000_cascade_reader_rows.up,
    down: migration_20261205_170000_cascade_reader_rows.down,
    name: '20261205_170000_cascade_reader_rows'
  },
];
