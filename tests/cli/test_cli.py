import pytest
from click.testing import CliRunner
from pathlib import Path
from unittest.mock import patch
import json
import yaml
from crawl4ai.cli import cli, load_config_file, parse_key_values
from crawl4ai.models import CrawlResult, MarkdownGenerationResult
import tempfile
import os
import click

@pytest.fixture
def runner():
    return CliRunner()

@pytest.fixture
def temp_config_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        old_home = os.environ.get('HOME')
        os.environ['HOME'] = tmpdir
        yield Path(tmpdir)
        if old_home:
            os.environ['HOME'] = old_home

@pytest.fixture
def sample_configs(temp_config_dir):
    configs = {
        'browser.yml': {
            'headless': True,
            'viewport_width': 1280,
            'user_agent_mode': 'random'
        },
        'crawler.yml': {
            'cache_mode': 'bypass',
            'wait_until': 'networkidle',
            'scan_full_page': True
        },
        'extract_css.yml': {
            'type': 'json-css',
            'params': {'verbose': True}
        },
        'css_schema.json': {
            'name': 'ArticleExtractor',
            'baseSelector': '.article',
            'fields': [
                {'name': 'title', 'selector': 'h1.title', 'type': 'text'},
                {'name': 'link', 'selector': 'a.read-more', 'type': 'attribute', 'attribute': 'href'}
            ]
        }
    }
    
    for filename, content in configs.items():
        path = temp_config_dir / filename
        with open(path, 'w') as f:
            if filename.endswith('.yml'):
                yaml.dump(content, f)
            else:
                json.dump(content, f)
                
    return {name: str(temp_config_dir / name) for name in configs}

class TestCLIBasics:
    def test_help(self, runner):
        result = runner.invoke(cli, ['--help'])
        assert result.exit_code == 0
        assert 'Crawl4AI CLI' in result.output

    def test_examples(self, runner):
        result = runner.invoke(cli, ['--example'])
        assert result.exit_code == 0
        assert 'Examples' in result.output

    def test_missing_url(self, runner):
        result = runner.invoke(cli)
        assert result.exit_code != 0
        assert 'URL argument is required' in result.output

class TestConfigParsing:
    def test_parse_key_values_basic(self):
        result = parse_key_values(None, None, "key1=value1,key2=true")
        assert result == {'key1': 'value1', 'key2': True}

    def test_parse_key_values_invalid(self):
        with pytest.raises(click.BadParameter):
            parse_key_values(None, None, "invalid_format")

class TestConfigLoading:
    def test_load_yaml_config(self, sample_configs):
        config = load_config_file(sample_configs['browser.yml'])
        assert config['headless'] is True
        assert config['viewport_width'] == 1280

    def test_load_json_config(self, sample_configs):
        config = load_config_file(sample_configs['css_schema.json'])
        assert config['name'] == 'ArticleExtractor'
        assert len(config['fields']) == 2

    def test_load_nonexistent_config(self):
        with pytest.raises(click.BadParameter):
            load_config_file('nonexistent.yml')

class TestLLMConfig:
    def test_llm_config_creation(self, temp_config_dir, runner):
        def input_simulation(inputs):
            return runner.invoke(cli, ['https://example.com', '-q', 'test question'], 
                               input='\n'.join(inputs))
            
class TestCrawlingFeatures:
    def test_basic_crawl(self, runner):
        result = runner.invoke(cli, ['https://example.com'])
        assert result.exit_code == 0


class TestErrorHandling:
    def test_invalid_config_file(self, runner):
        result = runner.invoke(cli, [
            'https://example.com',
            '--browser-config', 'nonexistent.yml'
        ])
        assert result.exit_code != 0

    def test_invalid_schema(self, runner, temp_config_dir):
        invalid_schema = temp_config_dir / 'invalid_schema.json'
        with open(invalid_schema, 'w') as f:
            f.write('invalid json')
            
        result = runner.invoke(cli, [
            'https://example.com',
            '--schema', str(invalid_schema)
        ])
        assert result.exit_code != 0

class TestDeepCrawlOutput:
    """Tests for deep crawl output formatting"""

    @pytest.fixture
    def mock_crawl_results(self):
        """Create mock CrawlResult objects simulating deep crawl results"""
        def make_result(url, content):
            markdown = MarkdownGenerationResult(
                raw_markdown=content,
                markdown_with_citations=content,
                references_markdown="",
                fit_markdown=content,
            )
            result = CrawlResult(
                url=url,
                html=f"<html>{content}</html>",
                success=True,
                metadata={"depth": 0},
            )
            result._markdown = markdown
            return result

        return [
            make_result("https://example.com/", "# Homepage\n\nWelcome to the homepage."),
            make_result("https://example.com/about", "# About\n\nAbout us page content."),
            make_result("https://example.com/contact", "# Contact\n\nContact information."),
        ]

    def test_deep_crawl_markdown_output_includes_all_pages(self, runner, mock_crawl_results):
        """Test that deep crawl with markdown output includes all pages, not just the first"""
        with patch('crawl4ai.cli.anyio.run') as mock_anyio_run:
            # Return list of results (simulating deep crawl)
            mock_anyio_run.return_value = mock_crawl_results

            result = runner.invoke(cli, [
                'crawl',
                'https://example.com',
                '--deep-crawl', 'bfs',
                '--max-pages', '3',
                '-o', 'markdown'
            ])

            assert result.exit_code == 0, f"CLI failed with: {result.output}"
            # Should contain content from ALL pages
            assert 'https://example.com/' in result.output
            assert 'https://example.com/about' in result.output
            assert 'https://example.com/contact' in result.output
            assert 'Homepage' in result.output
            assert 'About us page content' in result.output
            assert 'Contact information' in result.output

    def test_deep_crawl_markdown_fit_output_includes_all_pages(self, runner, mock_crawl_results):
        """Test that deep crawl with markdown-fit output includes all pages"""
        with patch('crawl4ai.cli.anyio.run') as mock_anyio_run:
            mock_anyio_run.return_value = mock_crawl_results

            result = runner.invoke(cli, [
                'crawl',
                'https://example.com',
                '--deep-crawl', 'bfs',
                '--max-pages', '3',
                '-o', 'markdown-fit'
            ])

            assert result.exit_code == 0, f"CLI failed with: {result.output}"
            # Should contain all URLs
            assert 'https://example.com/' in result.output
            assert 'https://example.com/about' in result.output
            assert 'https://example.com/contact' in result.output

    def test_deep_crawl_file_output_includes_all_pages(self, runner, mock_crawl_results, tmp_path):
        """Test that deep crawl with file output includes all pages"""
        output_file = tmp_path / "output.md"

        with patch('crawl4ai.cli.anyio.run') as mock_anyio_run:
            mock_anyio_run.return_value = mock_crawl_results

            result = runner.invoke(cli, [
                'crawl',
                'https://example.com',
                '--deep-crawl', 'bfs',
                '--max-pages', '3',
                '-o', 'markdown',
                '-O', str(output_file)
            ])

            assert result.exit_code == 0, f"CLI failed with: {result.output}"
            content = output_file.read_text()
            # Should contain content from ALL pages
            assert 'https://example.com/' in content
            assert 'https://example.com/about' in content
            assert 'https://example.com/contact' in content

    def test_deep_crawl_reports_failed_pages_and_keeps_the_rest(
        self, runner, mock_crawl_results, tmp_path
    ):
        """Test that failed pages do not stop the output of the others"""
        output_file = tmp_path / "output.md"
        # "about" was flagged as blocked but has content, "broken" never loaded
        mock_crawl_results[1].success = False
        mock_crawl_results[1].error_message = "Blocked by anti-bot protection"
        broken = CrawlResult(
            url="https://example.com/broken",
            html="",
            success=False,
            error_message="net::ERR_EMPTY_RESPONSE",
        )
        mock_crawl_results.insert(1, broken)

        with patch("crawl4ai.cli.anyio.run", return_value=mock_crawl_results):
            args = ["crawl", "https://example.com", "--deep-crawl", "bfs", "-o", "md"]
            result = runner.invoke(cli, [*args, "-O", str(output_file)])

        assert result.exit_code == 0, f"CLI failed with: {result.output}"
        assert "https://example.com/broken: net::ERR_EMPTY_RESPONSE" in result.output
        assert "https://example.com/about: Blocked by anti-bot" in result.output
        content = output_file.read_text()
        assert "https://example.com/broken" not in content
        assert "Homepage" in content
        assert "About us page content" in content
        assert "Contact information" in content

    def test_single_crawl_markdown_output_unchanged(self, runner):
        """Test that single (non-deep) crawl still works correctly"""
        markdown = MarkdownGenerationResult(
            raw_markdown="# Single Page\n\nContent here.",
            markdown_with_citations="# Single Page\n\nContent here.",
            references_markdown="",
        )
        single_result = CrawlResult(
            url="https://example.com/",
            html="<html>test</html>",
            success=True,
        )
        single_result._markdown = markdown

        with patch('crawl4ai.cli.anyio.run') as mock_anyio_run:
            # Return single result (not a list)
            mock_anyio_run.return_value = single_result

            result = runner.invoke(cli, [
                'crawl',
                'https://example.com',
                '-o', 'markdown'
            ])

            assert result.exit_code == 0, f"CLI failed with: {result.output}"
            assert '# Single Page' in result.output
            assert 'Content here' in result.output


def test_json_output_without_extractor_fails_early(runner):
    with patch("crawl4ai.cli.anyio.run") as run:
        result = runner.invoke(cli, ["crawl", "https://example.com", "-o", "json"])
    assert result.exit_code == 2
    assert "-o json needs an extraction strategy" in result.output
    run.assert_not_called()  # browser never started


def test_json_output_with_question_is_allowed(runner):
    with patch("crawl4ai.cli.anyio.run") as run, \
         patch("crawl4ai.cli.setup_llm_config", return_value=("openai/gpt-4o", "x")):
        runner.invoke(cli, ["crawl", "https://example.com", "-o", "json", "-q", "hi"])
    run.assert_called()  # no early error


def _crawler_cfg(runner, *args):
    with patch("crawl4ai.cli.anyio.run") as run:
        runner.invoke(cli, ["crawl", "https://example.com", "-o", "md", *args])
    return run.call_args.args[3]


def test_cache_bypassed_by_default(runner):
    from crawl4ai import CacheMode
    assert _crawler_cfg(runner).cache_mode == CacheMode.BYPASS


def test_crawler_param_cache_mode_is_honored(runner):
    # #2365: -c cache_mode=enabled was overridden and kept as a plain string
    from crawl4ai import CacheMode
    assert _crawler_cfg(runner, "-c", "cache_mode=enabled").cache_mode == CacheMode.ENABLED
    assert _crawler_cfg(runner, "-c", "cache_mode=enabled", "-bc").cache_mode == CacheMode.BYPASS


@pytest.mark.parametrize("args", ["-o md", "-o md-fit", "-o json", "-q hi"])
def test_failed_crawl_shows_its_error_and_keeps_the_output_file(
    runner, sample_configs, tmp_path, args
):
    failed = CrawlResult(
        url="https://example.com",
        html="",
        success=False,
        error_message="net::ERR_NAME_NOT_RESOLVED",
    )
    output_file = tmp_path / "output.md"
    output_file.write_text("earlier output")
    command = ["crawl", "https://example.com", *args.split(), "-O", str(output_file)]
    # -o json needs an extractor
    command += ["-e", sample_configs["extract_css.yml"]]
    command += ["-s", sample_configs["css_schema.json"]]
    with patch("crawl4ai.cli.anyio.run", return_value=failed):
        result = runner.invoke(cli, command)
    assert result.exit_code == 1
    assert "Error: net::ERR_NAME_NOT_RESOLVED" in result.output
    assert output_file.read_text() == "earlier output"


if __name__ == '__main__':
    pytest.main(['-v', '-s', '--tb=native', __file__])
