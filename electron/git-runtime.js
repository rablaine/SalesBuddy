const path = require('path');

function configureGit({env, execute, platform, cwd}) {
  const probe = file => execute(file, ['--version'],
    {cwd, env, windowsHide: true, timeout: 5000, stdio: 'ignore'});
  try {
    probe('git');
    return 'git';
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  if (platform === 'win32') {
    const roots = [
      env.ProgramW6432 || 'C:\\Program Files',
      env.ProgramFiles || 'C:\\Program Files',
      env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)',
    ];
    const candidates = roots.map(root => path.win32.join(root, 'Git', 'cmd', 'git.exe'));
    if (env.LOCALAPPDATA) {
      candidates.push(path.win32.join(env.LOCALAPPDATA, 'Programs', 'Git', 'cmd', 'git.exe'));
    }
    for (const candidate of new Set(candidates)) {
      try {
        probe(candidate);
      } catch (error) {
        if (error.code === 'ENOENT') continue;
        throw error;
      }
      const keys = Object.keys(env).filter(key => key.toLowerCase() === 'path');
      const key = keys[0] || 'Path';
      const previous = env[key];
      // Python, PowerShell and update helpers must inherit the same working Git.
      for (const duplicate of keys.slice(1)) delete env[duplicate];
      env[key] = path.win32.dirname(candidate) + (previous ? `;${previous}` : '');
      return candidate;
    }
  }
  throw Object.assign(new Error('Git could not be found on PATH or in standard install locations.'),
    {code: 'GIT_NOT_FOUND'});
}

module.exports = {configureGit};
