import { runTests, downloadAndUnzipVSCode } from '@vscode/test-electron';
import { chromium } from 'playwright';
import { mkdir, writeFile, access, readFile } from 'node:fs/promises';
import { execFileSync, spawn } from 'node:child_process';
import path from 'node:path';
import net from 'node:net';
delete process.env.ELECTRON_RUN_AS_NODE;
delete process.env.VSCODE_IPC_HOOK_CLI;
for (const key of ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy']) delete process.env[key];
process.env.NO_PROXY = 'localhost,127.0.0.1';
const project = path.resolve('../..');
const stamp = new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15);
const output = path.join(project, 'tmp/img-frontend', `run-${stamp}-scm`);
const root = path.join(output, 'repository');
await mkdir(path.join(root, 'docs'), { recursive: true });
await mkdir(path.join(root, 'src'));
function git(...args) { return execFileSync('git', args, { cwd: root }); }
function bac(...args) { return execFileSync('bac', ['--root', root, ...args], { cwd: root }); }
git('init'); git('config', 'user.name', 'BAC Test'); git('config', 'user.email', 'test@example.invalid');
await writeFile(path.join(root, 'src/main.ts'), 'export const value = 1;\n');
const originalPrompt = '  请检查工作区里的贡献记录。\r\n\r\n    保留换行，并把 <b>示例</b> 当作纯文本。  \r\n';
const promptFile = path.join(output, 'prompt.txt');
await writeFile(promptFile, originalPrompt);
const historyFile = 'docs/history.bac';
bac('init'); bac('record', '--event-type', 'human_instruction', '--source-type', 'human', '--summary', 'HEAD fixture', '--path', 'src/main.ts');
bac('--bac-file', historyFile, 'init');
git('add', '.'); git('commit', '-m', 'Fixture');
const historyBase = git('rev-parse', 'HEAD').toString().trim().slice(0, 8);
bac('--bac-file', historyFile, 'input', 'record', '--host', 'codex', '--message-file', promptFile, '--summary', 'Historical prompt fixture');
git('add', historyFile); git('commit', '-m', 'BAC history fixture');
const historyTarget = git('rev-parse', 'HEAD').toString().trim().slice(0, 8);
bac('--bac-file', historyFile, 'record', '--event-type', 'ai_generation', '--source-type', 'ai', '--summary', 'Later history event');
git('add', historyFile); git('commit', '-m', 'Later history fixture');
bac('record', '--event-type', 'ai_generation', '--source-type', 'ai', '--summary', 'Index fixture');
git('add', 'docs/contribution.bac');
bac('input', 'record', '--host', 'codex', '--message-file', promptFile, '--summary', 'Working tree fixture', '--summary-source', 'ai');
const server = net.createServer();
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const port = server.address().port;
await new Promise(resolve => server.close(resolve));
const executable = process.env.BAC_VSCODE_VERSION ? await downloadAndUnzipVSCode(process.env.BAC_VSCODE_VERSION) : process.env.BAC_VSCODE_EXECUTABLE || '/Applications/Visual Studio Code.app/Contents/MacOS/Code';
const untrusted = process.env.BAC_TEST_UNTRUSTED === '1' || process.argv.includes('--untrusted');
const profile = path.join(project, 'tmp', `scm-${Date.now().toString(36)}`);
await mkdir(path.join(profile, 'User'), { recursive: true });
await writeFile(path.join(profile, 'User/settings.json'), JSON.stringify({ 'security.workspace.trust.startupPrompt': 'never', 'security.workspace.trust.untrustedFiles': 'open', 'workbench.colorTheme': 'Default Dark Modern', 'workbench.startupEditor': 'none', 'workbench.secondarySideBar.defaultVisibility': 'hidden' }));
const testOptions = { vscodeExecutablePath: executable, extensionDevelopmentPath: path.resolve('.'), extensionTestsPath: path.resolve(`dist/test/${untrusted ? 'untrusted' : 'scm'}.integration.js`), extensionTestsEnv: { ...process.env, BAC_SCM_ROOT: root, BAC_TEST_OUTPUT: output }, launchArgs: [root, '--user-data-dir', profile, '--extensions-dir', path.join(output, 'extensions'), ...(untrusted ? [] : ['--disable-workspace-trust']), '--skip-welcome', '--skip-release-notes', '--disable-updates', '--disable-telemetry', '--disable-extension', 'github.copilot-chat', '--disable-extension', 'github.copilot', `--remote-debugging-port=${port}`] };
if (untrusted) {
  // test-electron always adds --disable-workspace-trust. Launch directly so this
  // regression exercises VS Code's real restricted-workspace policy.
  await new Promise((resolve, reject) => {
    const child = spawn(executable, [...testOptions.launchArgs, `--extensionDevelopmentPath=${testOptions.extensionDevelopmentPath}`, `--extensionTestsPath=${testOptions.extensionTestsPath}`], { env: testOptions.extensionTestsEnv, stdio: 'inherit' });
    child.on('error', reject);
    child.on('exit', code => code === 0 ? resolve() : reject(new Error(`Restricted workspace test exited ${code}`)));
  });
  console.log(`Restricted workspace tests passed. Evidence: ${output}`);
  process.exit(0);
}
const running = runTests(testOptions);
let testError;
running.catch(error => { testError = error; });
async function waitFile(name) {
  const end = Date.now() + 90_000;
  while (Date.now() < end) {
    if (testError) throw testError;
    try { return await readFile(path.join(output, name), 'utf8'); } catch { await new Promise(resolve => setTimeout(resolve, 100)); }
  }
  throw new Error(`Timed out: ${name}`);
}
let browser, page;
try {
  await waitFile('scm-ready');
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  page = browser.contexts().flatMap(context => context.pages()).find(page => page.url().includes('workbench'));
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.waitForTimeout(1200);
  await page.screenshot({ path: path.join(output, 'before-scm.jpg'), type: 'jpeg', quality: 85 });
  async function viewerFrames() {
    const result = [];
    for (const frame of page.frames()) {
      try {
        if (!await frame.locator('#source').count()) continue;
        // Background tabs can retain webviews with nonzero layout bounds.
        // Check every embedding iframe for visibility before counting it.
        let visible = true;
        for (let current = frame; current.parentFrame(); current = current.parentFrame()) {
          if (!await (await current.frameElement()).isVisible()) { visible = false; break; }
        }
        if (!visible) continue;
        const box = await (await frame.frameElement()).boundingBox();
        const viewport = page.viewportSize();
        if (box && box.width > 0 && box.height > 0 && box.x + box.width > 0 && box.y + box.height > 0 && box.x < viewport.width && box.y < viewport.height) result.push(frame);
      } catch (error) {
        if (!frame.isDetached() && !/frame (was|has been) detached/i.test(String(error))) throw error;
      }
    }
    return result;
  }
  async function assertViews(expected, absent = false, preview = false) {
    const deadline = Date.now() + 15_000;
    while (Date.now() < deadline) {
      const frames = await viewerFrames();
      const counts = [];
      let missing = false;
      for (const frame of frames) {
        const count = await frame.locator('#count').textContent({ timeout: 500 }).catch(() => undefined);
        const match = /^(\d+) events$/.exec(count);
        if (match) counts.push(Number(match[1]));
        if (count === 'Version absent') missing = true;
      }
      if (frames.length === expected.length + Number(absent) && expected.every(count => counts.includes(count)) && (!absent || missing) &&
          (!preview || await frames[0].locator('#open-baseline').isVisible().catch(() => false))) return frames;
      await page.waitForTimeout(100);
    }
    throw new Error(`Expected SCM counts ${JSON.stringify(expected)}, absent=${absent}`);
  }
  async function assertChanges(frame, expected, range) {
    await frame.locator('#changes-tab.active').waitFor();
    await frame.locator('#results-label').filter({ hasText: `${expected} changes` }).waitFor();
    const count = await frame.locator('.event-row').count();
    if (count !== expected) throw new Error(`Expected ${expected} changes, got ${count}`);
    await frame.locator('#compare-summary').filter({ hasText: range }).filter({ hasText: /unchanged events hidden/ }).waitFor();
  }
  // The native SCM Graph is available in newer VS Code versions. Expand the
  // real commit row and click its .bac child instead of synthesizing a diff.
  const graph = page.locator('.scm-history-view');
  const realGraphClick = (await graph.count()) > 0;
  if (realGraphClick) {
    const commit = graph.locator('.monaco-list-row').filter({ hasText: 'BAC history fixture' });
    await commit.click();
    const historyChange = graph.locator('.monaco-list-row').filter({ hasText: 'history.bac' });
    if (!await historyChange.count()) await commit.press('ArrowRight');
    await historyChange.click({ timeout: 8000 });
    const [history] = await assertViews([2], false, true);
    await assertChanges(history, 1, `Commit ${historyBase} → Commit ${historyTarget}`);
    await history.locator('.event-row[data-source="human"][data-change="added"]').click();
    await assertOriginalPrompt(history);
    await page.screenshot({ path: path.join(output, 'after-history-diff.jpg'), type: 'jpeg', quality: 85 });
    await verify(history);
    await history.locator('#open-baseline').click();
    const [historicalBaseline] = await assertViews([1]);
    await verify(historicalBaseline);
  }
  // Click the real Source Control resource row, as a user would.
  const resources = page.locator('.scm-view:not(.scm-history-view) .monaco-list-row').filter({ hasText: 'contribution.bac' });
  await resources.last().click();
  const [clicked] = await assertViews([4], false, true);
  await assertChanges(clicked, 1, 'Index → Working tree');
  await writeFile(path.join(output, 'click-done'), 'done');
  await waitFile('command-done');
  const [working] = await assertViews([4], false, true);
  await working.locator('#validation').filter({ hasText: /Verification passed|Verification warnings/ }).waitFor();
  await working.locator('#timeline-tab').click();
  if (await working.locator('.event-row').count() !== 4) throw new Error('Full timeline must remain available.');
  async function assertOriginalPrompt(frame) {
    const prompt = frame.locator('#detail pre.original-prompt');
    await prompt.waitFor();
    if (await prompt.textContent() !== originalPrompt) throw new Error('The original prompt must preserve exact text and whitespace.');
    if (await prompt.locator('b').count()) throw new Error('Prompt markup must be displayed as text.');
  }
  await working.locator('.event-row').filter({ hasText: 'Working tree fixture' }).click();
  await assertOriginalPrompt(working);
  await working.locator('.event-row').filter({ hasText: 'HEAD fixture' }).click();
  const legacyMessage = 'Only a summary was recorded. The legacy command did not capture the original prompt.';
  await working.getByText(legacyMessage, { exact: true }).waitFor();
  await working.locator('#changes-tab').click();
  await assertChanges(working, 1, 'Index → Working tree');
  await working.locator('.event-row[data-source="human"][data-change="added"]').click();
  await working.locator('#detail h2').filter({ hasText: 'Working tree fixture' }).waitFor();
  await assertOriginalPrompt(working);
  await page.screenshot({ path: path.join(output, 'after-changes-only.jpg'), type: 'jpeg', quality: 85 });
  await writeFile(path.join(output, 'scm-done'), 'done');
  await waitFile('staged-ready');
  await page.locator('.scm-view .monaco-list-row').filter({ hasText: 'contribution.bac' }).first().click();
  let [indexView] = await assertViews([3], false, true);
  await assertChanges(indexView, 1, /HEAD.*→ Index/);
  async function verify(frame) {
    await frame.locator('#verify').click();
    await frame.locator('#validation').filter({ hasText: /Verification passed|Verification warnings/ }).waitFor();
    await frame.locator('#verification > summary').click();
    await frame.locator('#verification-content').filter({ hasText: 'Snapshot digest sha256:' }).waitFor();
  }
  await verify(indexView);
  await page.screenshot({ path: path.join(output, 'after-staged-verified.jpg'), type: 'jpeg', quality: 85 });
  await indexView.getByRole('button', { name: /^AI / }).click();
  if (await indexView.locator('.event-row:not([data-source="ai"])').count()) throw new Error('Per-side source filter failed.');
  await indexView.getByRole('button', { name: /^All / }).click();
  await page.setViewportSize({ width: 1000, height: 900 });
  await page.screenshot({ path: path.join(output, 'after-narrow.jpg'), type: 'jpeg', quality: 85 });
  await indexView.locator('#language').selectOption('zh-CN');
  async function localizedViews(language, source) {
    const deadline = Date.now() + 15_000;
    while (Date.now() < deadline) {
      const frames = await viewerFrames();
      for (const frame of frames) {
        try {
          if (await frame.locator('html').getAttribute('lang', { timeout: 500 }) === language && await frame.locator('#source').textContent() === source) return frame;
        } catch (error) {
          if (!frame.isDetached() && !/frame (was|has been) detached/i.test(String(error))) throw error;
        }
      }
      await page.waitForTimeout(100);
    }
    throw new Error('Source labels were not localized.');
  }
  const chineseIndex = await localizedViews('zh-CN', '暂存区');
  await chineseIndex.locator('#timeline-tab').click();
  await chineseIndex.locator('.event-row').filter({ hasText: 'HEAD fixture' }).click();
  await chineseIndex.getByText('仅记录摘要。旧版兼容命令未采集原文。', { exact: true }).waitFor();
  await chineseIndex.locator('#changes-tab').click();
  await page.screenshot({ path: path.join(output, 'after-chinese-sides.jpg'), type: 'jpeg', quality: 85 });
  await chineseIndex.locator('#language').selectOption('en');
  indexView = await localizedViews('en', 'Index');
  await page.setViewportSize({ width: 1600, height: 1000 });
  await writeFile(path.join(output, 'staged-done'), 'done');
  await waitFile('light-ready');
  const [lightView] = await assertViews([3], false, true);
  await verify(lightView);
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(output, 'after-light.jpg'), type: 'jpeg', quality: 85 });
  await writeFile(path.join(output, 'light-done'), 'done');
  await waitFile('index-refresh-ready');
  const [indexFrame] = await assertViews([4], false, true);
  await indexFrame.locator('#validation').filter({ hasText: 'Not verified' }).waitFor();
  await page.screenshot({ path: path.join(output, 'after-index-refresh.jpg'), type: 'jpeg', quality: 85 });
  await indexFrame.locator('#open-baseline').click();
  const [baselineFrame] = await assertViews([2]);
  await verify(baselineFrame);
  await writeFile(path.join(output, 'index-refresh-done'), 'done');
  for (const name of ['removed-event', 'deleted', 'renamed', 'added', 'absent', 'corrupt']) {
    const expectations = JSON.parse(await waitFile(`${name}-ready`));
    if (name === 'renamed') {
      await page.locator('.scm-view .monaco-list-row').filter({ hasText: 'renamed.bac' }).first().click();
    }
    let frames;
    if (expectations.error) {
      const deadline = Date.now() + 15_000;
      while (Date.now() < deadline) {
        frames = await viewerFrames();
        if (frames.length) break;
        await page.waitForTimeout(100);
      }
      if (!frames?.length) throw new Error('Error-state viewer did not open.');
    } else frames = await assertViews(expectations.counts, expectations.absent, ['removed-event', 'renamed'].includes(name));
    if (expectations.error) {
      const frame = frames.at(-1);
      await frame.locator('#count').filter({ hasText: 'Unable to read' }).waitFor();
      await frame.locator('#notice').filter({ hasText: /ZIP container/ }).waitFor();
      if (!await frame.locator('#verify').isDisabled()) throw new Error('Corrupt ledger verification was enabled.');
    }
    if (name === 'removed-event') {
      await assertChanges(frames[0], 1, 'Index → Working tree');
      await frames[0].locator('.event-row[data-change="removed"]').filter({ hasText: 'Index fixture' }).waitFor();
    }
    if (name === 'added') {
      await frames[0].locator('#changes-tab').click();
      await frames[0].locator('#baseline').selectOption('head-index');
      await frames[0].locator('#compare').click();
      await frames[0].locator('.event-row[data-change="added"]').filter({ hasText: 'HEAD fixture' }).click();
      await frames[0].getByText(legacyMessage, { exact: true }).waitFor();
    }
    if (name === 'renamed') {
      await assertChanges(frames[0], 0, /contribution\.bac.*→ Index \(renamed\.bac\)/);
    }
    await page.screenshot({ path: path.join(output, `after-${name}.jpg`), type: 'jpeg', quality: 85 });
    await writeFile(path.join(output, `${name}-done`), 'done');
  }
  await waitFile('all-done');
  await running;
  await writeFile(path.join(output, 'scm-ui-result.json'), JSON.stringify({ status: 'pass', realWorkingTreeClick: true, realIndexClick: true, realGraphClick, singlePane: true, removedEvent: true, verificationOfBothVersions: true, sourceFilters: true, localizedSources: true, narrow: true, themes: true, mutableRefresh: true, addedDeletedRenamed: true, absentAndErrorUI: true }));
  console.log(`SCM UI tests passed. Screenshots: ${output}`);
} catch (error) {
  if (page) await page.screenshot({ path: path.join(output, 'failure.jpg'), type: 'jpeg', quality: 85 }).catch(() => {});
  await writeFile(path.join(output, 'click-done'), 'done');
  await writeFile(path.join(output, 'scm-done'), 'done');
  for (const name of ['staged', 'light', 'index-refresh', 'removed-event', 'deleted', 'renamed', 'added', 'absent', 'corrupt']) await writeFile(path.join(output, `${name}-done`), 'done');
  await running.catch(() => {});
  throw error;
} finally { if (browser) await browser.close(); }
