"""
Tests for MSX integration functionality.

Tests the MSX API client, milestone picker, and task creation features.
Note: These tests mock the actual MSX API calls to avoid external dependencies.
"""
import pytest
from pathlib import Path
from types import SimpleNamespace
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch, MagicMock
from app.models import db, Milestone, MsxTask, Note, Customer
from app.services.msx_api import (
    extract_account_id_from_url,
    build_milestone_url,
    build_task_url,
    TASK_CATEGORIES,
    HVA_TASK_CATEGORIES,
    MILESTONE_STATUS_ORDER,
)


class TestMsxApiHelpers:
    """Tests for MSX API helper functions."""
    
    def test_extract_account_id_from_url_valid(self):
        """Test extracting account ID from a valid MSX URL."""
        url = 'https://microsoftsales.crm.dynamics.com/main.aspx?appid=abc&pagetype=entityrecord&etn=account&id=12345678-1234-1234-1234-123456789abc'
        result = extract_account_id_from_url(url)
        assert result == '12345678-1234-1234-1234-123456789abc'
    
    def test_extract_account_id_from_url_no_id(self):
        """Test extracting account ID when URL has no id parameter."""
        url = 'https://microsoftsales.crm.dynamics.com/main.aspx?appid=abc&pagetype=entityrecord'
        result = extract_account_id_from_url(url)
        assert result is None
    
    def test_extract_account_id_from_url_empty(self):
        """Test extracting account ID from empty string."""
        result = extract_account_id_from_url('')
        assert result is None
    
    def test_extract_account_id_from_url_none(self):
        """Test extracting account ID from None."""
        result = extract_account_id_from_url(None)
        assert result is None
    
    def test_build_milestone_url(self):
        """Test building MSX milestone URL from ID."""
        milestone_id = 'abc123-def456'
        url = build_milestone_url(milestone_id)
        assert 'msp_engagementmilestone' in url
        assert milestone_id in url
    
    def test_build_task_url(self):
        """Test building MSX task URL from ID."""
        task_id = 'task-789'
        url = build_task_url(task_id)
        assert 'task' in url.lower()
        assert task_id in url

    @pytest.mark.parametrize('fetch_kind', ['account', 'opportunity', 'milestone'])
    def test_milestone_queries_include_current_owner(self, fetch_kind):
        """Every sync fetch returns the milestone owner, not the opportunity owner."""
        from app.services.msx_api import (
            batch_get_milestones, batch_get_milestones_by_id, get_milestones_by_account,
        )

        raw = {
            'msp_engagementmilestoneid': 'owner-milestone',
            '_msp_opportunityid_value': 'owner-opportunity',
            '_ownerid_value': 'new-owner-id',
            '_ownerid_value@OData.Community.Display.V1.FormattedValue': 'New Seller',
            'msp_OpportunityId': {
                '_ownerid_value@OData.Community.Display.V1.FormattedValue': 'Deal Owner',
            },
        }
        response = MagicMock(status_code=200)
        response.json.return_value = {'value': [raw]}
        with patch('app.services.msx_api._msx_request', return_value=response) as request, \
             patch('app.services.msx_api.query_entity', return_value={
                 'success': True, 'records': [raw],
             }) as query:
            if fetch_kind == 'account':
                result = get_milestones_by_account('owner-account')
                milestone = result['milestones'][0]
                url = request.call_args.args[1]
                selected = url.split('&$select=', 1)[1].split('&', 1)[0].split(',')
            elif fetch_kind == 'opportunity':
                result = batch_get_milestones(['owner-opportunity'])
                milestone = result['by_opportunity']['owner-opportunity'][0]
                selected = query.call_args.kwargs['select']
            else:
                result = batch_get_milestones_by_id(['owner-milestone'])
                milestone = result['by_id']['owner-milestone']
                selected = query.call_args.kwargs['select']

        assert result['success'] is True
        assert '_ownerid_value' in selected
        assert milestone['owner_name'] == 'New Seller'


class TestSyncFetchCompleteness:
    """Sync reads must consume all pages or explicitly fail."""

    def test_null_milestone_options_are_cleared_not_stringified(self):
        """Null option values must not become the visible text 'None'."""
        from app.services.msx_api import _parse_milestone_record

        milestone = _parse_milestone_record({
            'msp_engagementmilestoneid': 'cleared-options',
            'msp_commitmentrecommendation': None,
            'msp_milestonecategory': None,
        })
        assert milestone['customer_commitment'] == ''
        assert milestone['milestone_category'] == ''

    def test_repeated_continuation_link_fails_without_partial_records(self):
        """A looping nextLink cannot be mistaken for a complete inventory."""
        from app.services import msx_api

        response = {
            'success': True, 'records': [{'id': 'partial'}],
            'next_link': 'https://example.test/repeated',
        }
        with patch.object(msx_api, 'query_next_page', return_value=response) as query:
            result = msx_api._collect_query_pages(response)
        assert result['success'] is False
        assert result['records'] == []
        assert 'repeated' in result['error']
        query.assert_called_once()

    @pytest.mark.parametrize(
        'kind', ['batch_opportunities', 'batch_milestones', 'batch_ids',
                 'account_milestones', 'account_opportunities'],
    )
    @pytest.mark.parametrize('failed_page', [None, 0, 1])
    def test_pagination_and_failures(self, kind, failed_page):
        """A later page is required, not optional evidence of a complete sync."""
        from app.services import msx_api

        responses = []
        for index in range(3):
            response = MagicMock(status_code=200, text='Service unavailable')
            response.json.return_value = {
                'value': [{
                    'opportunityid': f'opp-{index}',
                    '_parentaccountid_value': 'account',
                    'msp_engagementmilestoneid': f'ms-{index}',
                    '_msp_opportunityid_value': 'opportunity',
                    '_msp_parentaccount_value': 'account',
                    'msp_milestonecategory': 861980001,
                    'msp_milestonecategory@OData.Community.Display.V1.FormattedValue':
                        'Production',
                }],
                **({'@odata.nextLink': f'https://example.test/page-{index + 1}'}
                   if index < 2 else {}),
            }
            if index == failed_page:
                response.status_code = 503
            responses.append(response)

        with patch.object(msx_api, '_msx_request', side_effect=responses) as request:
            if kind == 'batch_opportunities':
                result = msx_api.batch_get_opportunities(['account'])
                records = result.get('by_account', {}).get('account', [])
            elif kind == 'batch_milestones':
                result = msx_api.batch_get_milestones(['opportunity'])
                records = result.get('by_opportunity', {}).get('opportunity', [])
            elif kind == 'batch_ids':
                result = msx_api.batch_get_milestones_by_id(['ms-0', 'ms-1', 'ms-2'])
                records = list(result.get('by_id', {}).values())
            elif kind == 'account_milestones':
                result = msx_api.get_milestones_by_account('account')
                records = result.get('milestones', [])
            else:
                result = msx_api.get_opportunities_by_account('account')
                records = result.get('opportunities', [])

        if failed_page is not None:
            assert result['success'] is False
            assert '503' in result['error']
            assert request.call_count == failed_page + 1
        else:
            assert result['success'] is True
            assert len(records) == 3
            assert request.call_count == 3
            assert '$top=' not in request.call_args_list[0].args[1]
            if 'milestones' in kind or kind == 'batch_ids':
                assert all(record['milestone_category'] == 'Production' for record in records)
                assert all(record['msx_account_id'] == 'account' for record in records)


class TestTaskTeamMembership:
    """Task creation keeps the local and remote milestone team in sync."""

    def test_account_task_uses_verified_binding_without_joining_a_milestone(self):
        """Account tasks keep HVA fields and ownership but do not join milestone teams."""
        from app.services.msx_api import create_task

        account_id = 'aabbccdd-1111-2222-3333-444455556666'
        response = MagicMock(status_code=204)
        response.headers = {
            'OData-EntityId': 'https://example.test/tasks(11111111-2222-3333-4444-555555555555)',
        }
        with (
            patch('app.services.msx_api.get_current_user_id', return_value='current-user'),
            patch('app.services.msx_api._msx_request', return_value=response) as request,
            patch('app.services.msx_api._ensure_task_milestone_team') as join,
        ):
            result = create_task(None, 'Account workshop', 861980004, account_id=account_id)

        assert result['success'] is True
        payload = request.call_args.kwargs['json_data']
        assert payload['regardingobjectid_account_task@odata.bind'] == f'/accounts({account_id})'
        assert 'regardingobjectid_msp_engagementmilestone@odata.bind' not in payload
        assert payload['msp_taskcategory'] == 861980004
        assert payload['ownerid@odata.bind'] == '/systemusers(current-user)'
        join.assert_not_called()

    @pytest.mark.parametrize('milestone,account', [(None, None), ('milestone', 'account')])
    def test_task_requires_exactly_one_regarding_target(self, milestone, account):
        """Invalid regarding combinations fail before authentication or remote creation."""
        from app.services.msx_api import create_task

        with patch('app.services.msx_api._msx_request') as request:
            result = create_task(milestone, 'Task', 861980004, account_id=account)
        assert result['success'] is False
        assert result['error']
        request.assert_not_called()

    @pytest.mark.parametrize('category', [861980004, 861980012])
    @pytest.mark.parametrize('on_team', [False, True])
    def test_create_task_joins_only_when_not_cached_on_team(self, db_session, category, on_team):
        """HVA and ordinary tasks join once, using only cached membership."""
        from app.services.msx_api import create_task

        milestone = Milestone(
            msx_milestone_id='aabbccdd-1111-2222-3333-444455556666',
            url='https://example.test/task-team',
            on_my_team=on_team,
        )
        db_session.add(milestone)
        db_session.commit()
        response = MagicMock(status_code=204)
        response.headers = {
            'OData-EntityId': 'https://example.test/tasks(11111111-2222-3333-4444-555555555555)',
        }
        with patch('app.services.msx_api.get_current_user_id', return_value='current-user'), \
             patch('app.services.msx_api._msx_request', return_value=response) as request, \
             patch('app.services.msx_api.add_user_to_milestone_team', return_value={
                 'success': True, 'already_on_team': True,
             }) as join:
            result = create_task(milestone.msx_milestone_id.upper(), 'Task', category)
            assert result['success'] is True
            assert result['joined_team'] is True
            db_session.refresh(milestone)
            assert milestone.on_my_team is True
            assert join.call_count == (0 if on_team else 1)
            assert request.call_count == 1
            create_task(milestone.msx_milestone_id, 'Another task', category)
            assert join.call_count == (0 if on_team else 1)

    def test_join_failure_preserves_created_task_and_warns(self, db_session, caplog):
        """A failed join never hides task creation or marks the cached team flag true."""
        from app.services.msx_api import create_task

        milestone = Milestone(
            msx_milestone_id='join-failure',
            url='https://example.test/task-team-failure',
            on_my_team=False,
        )
        db_session.add(milestone)
        db_session.commit()
        response = MagicMock(status_code=204)
        response.headers = {
            'OData-EntityId': 'https://example.test/tasks(11111111-2222-3333-4444-555555555555)',
        }
        with patch('app.services.msx_api.get_current_user_id', return_value='current-user'), \
             patch('app.services.msx_api._msx_request', return_value=response), \
             patch('app.services.msx_api.add_user_to_milestone_team', return_value={
                 'success': False, 'error': 'Access denied',
             }):
            result = create_task(milestone.msx_milestone_id, 'Task', 861980004)

        assert result['success'] is True
        assert result['task_id'] == '11111111-2222-3333-4444-555555555555'
        assert result['joined_team'] is False
        assert 'task was created' in result['team_warning']
        assert 'Access denied' in result['team_warning']
        db_session.refresh(milestone)
        assert milestone.on_my_team is False
        assert 'Access denied' in caplog.text

    def test_failed_task_creation_does_not_join_team(self, db_session):
        """Remote task failures do not change milestone membership."""
        from app.services.msx_api import create_task

        with patch('app.services.msx_api.get_current_user_id', return_value='current-user'), \
             patch('app.services.msx_api._msx_request', return_value=MagicMock(
                 status_code=400, text='Invalid task',
             )), \
             patch('app.services.msx_api.add_user_to_milestone_team') as join:
            result = create_task('failed-task-milestone', 'Task', 861980004)

        assert result['success'] is False
        join.assert_not_called()

    def test_team_cache_write_failure_keeps_task_successful(self, db_session, caplog):
        """A local cache failure cannot turn a confirmed task into a retryable failure."""
        from sqlalchemy.exc import SQLAlchemyError
        from app.services.msx_api import create_task

        milestone = Milestone(
            msx_milestone_id='team-cache-failure',
            url='https://example.test/task-team-cache',
            on_my_team=False,
        )
        db_session.add(milestone)
        db_session.commit()
        response = MagicMock(status_code=204)
        response.headers = {
            'OData-EntityId': 'https://example.test/tasks(11111111-2222-3333-4444-555555555555)',
        }
        with patch('app.services.msx_api.get_current_user_id', return_value='current-user'), \
             patch('app.services.msx_api._msx_request', return_value=response), \
             patch('app.services.msx_api.add_user_to_milestone_team', return_value={
                 'success': True,
             }), \
             patch.object(db_session, 'commit', side_effect=SQLAlchemyError('Cache unavailable')):
            result = create_task(milestone.msx_milestone_id, 'Task', 861980004)

        assert result['success'] is True
        assert result['task_id'] == '11111111-2222-3333-4444-555555555555'
        assert 'could not save milestone team' in result['team_warning']
        db_session.refresh(milestone)
        assert milestone.on_my_team is False
        assert 'Cache unavailable' in caplog.text


class TestTaskCategories:
    """Tests for task category constants."""
    
    def test_task_categories_not_empty(self):
        """Test that task categories list is populated."""
        assert len(TASK_CATEGORIES) > 0
    
    def test_task_categories_have_required_fields(self):
        """Test that each category has required fields."""
        for cat in TASK_CATEGORIES:
            assert 'value' in cat
            assert 'label' in cat
            assert 'is_hva' in cat
            assert isinstance(cat['value'], int)
            assert isinstance(cat['label'], str)
            assert isinstance(cat['is_hva'], bool)
    
    def test_hva_categories_exist(self):
        """Test that HVA categories are defined."""
        assert len(HVA_TASK_CATEGORIES) > 0
        
        # Verify HVA categories are in the main list
        hva_codes = [c['value'] for c in TASK_CATEGORIES if c['is_hva']]
        assert len(hva_codes) == len(HVA_TASK_CATEGORIES)

    def test_fy27_hva_category_changes(self):
        """FY27 HVA categories include assessments/RFPs but not briefings."""
        assert 861980014 in HVA_TASK_CATEGORIES
        assert 861980009 in HVA_TASK_CATEGORIES
        assert 861980008 not in HVA_TASK_CATEGORIES

    def test_hva_flag_migration_reconciles_existing_tasks(self, app):
        """Existing task flags follow the current HVA category policy."""
        from app.migrations import _reconcile_msx_task_hva_flags

        with app.app_context():
            customer = Customer(
                name='HVA Migration Customer',
                tpid='hva-migration-123',
            )
            milestone = Milestone(
                title='HVA migration milestone',
                url='https://example.test/hva-migration',
                customer=customer,
            )
            db.session.add(milestone)
            db.session.flush()
            assessment = MsxTask(
                msx_task_id='migration-assessment',
                subject='Assessment',
                task_category=861980014,
                is_hva=False,
                milestone_id=milestone.id,
            )
            briefing = MsxTask(
                msx_task_id='migration-briefing',
                subject='Briefing',
                task_category=861980008,
                is_hva=True,
                milestone_id=milestone.id,
            )
            db.session.add_all([assessment, briefing])
            db.session.commit()

            _reconcile_msx_task_hva_flags(db, inspect(db.engine))
            db.session.refresh(assessment)
            db.session.refresh(briefing)

            assert assessment.is_hva is True
            assert briefing.is_hva is False

    def test_hva_column_migration_preserves_legacy_values(self, tmp_path):
        """Existing classification values populate the new HVA column."""
        from app.migrations import _migrate_msx_task_hva_column

        engine = create_engine(f"sqlite:///{tmp_path / 'legacy-tasks.db'}")
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        legacy_db = SimpleNamespace(engine=engine, session=session)
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))
                connection.execute(text("INSERT INTO customers (id) VALUES (1)"))
                connection.execute(text(
                    "CREATE TABLE msx_tasks ("
                    "id INTEGER PRIMARY KEY, "
                    "is_hok BOOLEAN NOT NULL DEFAULT 0"
                    ")"
                ))
                connection.execute(text(
                    "INSERT INTO msx_tasks (id, is_hok) VALUES (1, 1), (2, 0)"
                ))

            _migrate_msx_task_hva_column(legacy_db, inspect(engine))
            rows = session.execute(text(
                "SELECT id, is_hva FROM msx_tasks ORDER BY id"
            )).all()

            assert rows == [(1, 1), (2, 0)]

            _migrate_msx_task_hva_column(legacy_db, inspect(engine))
            columns = {
                column['name'] for column in inspect(engine).get_columns('msx_tasks')
            }
            assert columns == {'id', 'is_hva'}
            assert len(list(tmp_path.glob('legacy-tasks.db.task-hva-*.bak'))) == 1
        finally:
            session.close()
            engine.dispose()
    
    def test_milestone_status_order(self):
        """Test that milestone statuses have sort order defined."""
        # Active statuses should sort before completed/cancelled
        assert MILESTONE_STATUS_ORDER.get('On Track', 99) < MILESTONE_STATUS_ORDER.get('Completed', 99)
        assert MILESTONE_STATUS_ORDER.get('Blocked', 99) < MILESTONE_STATUS_ORDER.get('Cancelled', 99)


class TestMsxTaskModel:
    """Tests for MsxTask model."""
    
    def test_msx_task_creation(self, app, db_session, sample_user, sample_customer):
        """Test creating an MsxTask."""
        with app.app_context():
            from app.models import User, Customer
            user = User.query.first()
            customer = Customer.query.first()
            
            # Create milestone first
            milestone = Milestone(
                msx_milestone_id='milestone-123',
                url='https://example.com/milestone/123',
                msx_status='On Track',
                customer_id=customer.id
            )
            db.session.add(milestone)
            
            # Create note
            from datetime import date
            note = Note(
                customer_id=customer.id,
                call_date=date.today(),
                content='<p>Test content</p>'
            )
            db.session.add(note)
            db.session.commit()
            
            # Create task
            task = MsxTask(
                msx_task_id='task-456',
                msx_task_url='https://example.com/task/456',
                subject='Test Task',
                description='Test description',
                task_category=861980004,
                task_category_name='Azure Workshop',
                duration_minutes=60,
                is_hva=True,
                note_id=note.id,
                milestone_id=milestone.id
            )
            db.session.add(task)
            db.session.commit()
            
            assert task.id is not None
            assert task.msx_task_id == 'task-456'
            assert task.is_hva is True
            assert task.milestone == milestone
            assert task.note == note
    
    def test_msx_task_relationships(self, app, db_session, sample_user, sample_customer):
        """Test MsxTask relationships to milestone and note."""
        with app.app_context():
            from app.models import User, Customer
            from datetime import date
            
            user = User.query.first()
            customer = Customer.query.first()
            
            milestone = Milestone(
                msx_milestone_id='rel-milestone',
                url='https://example.com/milestone'
            )
            db.session.add(milestone)
            
            note = Note(
                customer_id=customer.id,
                call_date=date.today(),
                content='<p>Content</p>'
            )
            note.milestones.append(milestone)
            db.session.add(note)
            db.session.commit()
            
            task = MsxTask(
                msx_task_id='rel-task',
                msx_task_url='https://example.com/task',
                subject='Relationship Test',
                task_category=1,
                task_category_name='Test',
                note_id=note.id,
                milestone_id=milestone.id
            )
            db.session.add(task)
            db.session.commit()
            
            # Test relationships work both ways
            assert task in milestone.tasks
            assert task in note.msx_tasks


class TestMsxRoutes:
    """Tests for MSX API routes."""
    
    def test_task_categories_endpoint(self, client, app):
        """Test GET /api/msx/task-categories returns categories."""
        response = client.get('/api/msx/task-categories')
        assert response.status_code == 200
        
        data = response.get_json()
        assert data['success'] is True
        assert 'categories' in data
        assert len(data['categories']) > 0
    
    def test_task_categories_have_hva_flags(self, client, app):
        """Test that task categories include HVA flags."""
        response = client.get('/api/msx/task-categories')
        data = response.get_json()
        
        hva_categories = [c for c in data['categories'] if c['is_hva']]
        non_hva_categories = [c for c in data['categories'] if not c['is_hva']]
        
        assert len(hva_categories) > 0
        assert len(non_hva_categories) > 0
    
    def test_milestones_for_customer_no_tpid(self, client, app, db_session, sample_customer):
        """Test milestones endpoint when customer has no TPID URL."""
        # Ensure customer has no tpid_url
        with app.app_context():
            customer = db.session.get(Customer, sample_customer.id)
            customer.tpid_url = None
            db.session.commit()
        
        response = client.get(f'/api/msx/milestones-for-customer/{sample_customer.id}')
        assert response.status_code == 200
        
        data = response.get_json()
        assert data['success'] is False
        assert data['needs_tpid'] is True
    
    def test_milestones_for_customer_not_found(self, client, app):
        """Test milestones endpoint with invalid customer ID."""
        response = client.get('/api/msx/milestones-for-customer/99999')
        assert response.status_code == 200
        
        data = response.get_json()
        assert data['success'] is False
        assert 'not found' in data['error'].lower()
    
    @patch('app.services.milestone_picker.get_my_milestone_team_ids')
    @patch('app.services.milestone_picker.get_milestones_by_account')
    def test_milestones_for_customer_success(
        self, mock_get_milestones, mock_get_team_ids, client, app, db_session, sample_customer,
    ):
        """Test milestones endpoint returns MSX milestones."""
        # Set up customer with valid TPID URL (needs proper GUID format)
        with app.app_context():
            customer = db.session.get(Customer, sample_customer.id)
            customer.tpid_url = 'https://microsoftsales.crm.dynamics.com/main.aspx?id=12345678-1234-1234-1234-123456789abc'
            db.session.commit()
        
        # Mock the MSX API response
        mock_get_milestones.return_value = {
            'success': True,
            'milestones': [
                {
                    'msp_engagementmilestoneid': 'ms-1',
                    'msp_name': 'Test Milestone',
                    'msp_status': 'On Track',
                    'msp_milestonenumber': 'MS-001'
                }
            ]
        }
        mock_get_team_ids.return_value = {'success': True, 'milestone_ids': set()}
        
        response = client.get(f'/api/msx/milestones-for-customer/{sample_customer.id}')
        assert response.status_code == 200
        
        data = response.get_json()
        assert data['success'] is True
        assert len(data['milestones']) == 1
        assert data['milestones'][0]['msp_name'] == 'Test Milestone'
    
    @patch('app.services.milestone_picker.get_my_milestone_team_ids')
    @patch('app.services.milestone_picker.get_milestones_by_account')
    def test_milestones_for_customer_on_my_team_from_msx(
        self, mock_get_milestones, mock_get_team_ids, client, app, db_session, sample_customer
    ):
        """Test milestone dropdown shows on_my_team from live MSX team membership."""
        with app.app_context():
            customer = db.session.get(Customer, sample_customer.id)
            customer.tpid_url = 'https://microsoftsales.crm.dynamics.com/main.aspx?id=12345678-1234-1234-1234-123456789abc'
            db.session.commit()
        
        ms_id_on_team = 'aaaa1111-2222-3333-4444-555566667777'
        ms_id_not_on_team = 'bbbb1111-2222-3333-4444-555566667777'
        
        mock_get_milestones.return_value = {
            'success': True,
            'milestones': [
                {'id': ms_id_on_team, 'name': 'Fabric F64 SKU', 'status': 'On Track'},
                {'id': ms_id_not_on_team, 'name': 'Other Milestone', 'status': 'Completed'},
            ]
        }
        mock_get_team_ids.return_value = {
            'success': True,
            'milestone_ids': {ms_id_on_team},
        }
        
        response = client.get(f'/api/msx/milestones-for-customer/{sample_customer.id}')
        data = response.get_json()
        
        assert data['success'] is True
        assert len(data['milestones']) == 2
        assert data['milestones'][0]['on_my_team'] is True
        assert data['milestones'][1]['on_my_team'] is False
    
    @patch('app.services.milestone_picker.get_my_milestone_team_ids')
    @patch('app.services.milestone_picker.get_milestones_by_account')
    def test_milestones_for_customer_team_check_failure_falls_back(
        self, mock_get_milestones, mock_get_team_ids, client, app, db_session, sample_customer
    ):
        """Test that if MSX team check fails, it falls back to local DB record."""
        with app.app_context():
            customer = db.session.get(Customer, sample_customer.id)
            customer.tpid_url = 'https://microsoftsales.crm.dynamics.com/main.aspx?id=12345678-1234-1234-1234-123456789abc'
            db.session.commit()
        
        mock_get_milestones.return_value = {
            'success': True,
            'milestones': [
                {'id': 'ms-no-local-record', 'name': 'New Milestone', 'status': 'On Track'},
            ]
        }
        # Simulate team check failure
        mock_get_team_ids.return_value = {
            'success': False,
            'error': 'Request timed out',
            'milestone_ids': set(),
        }
        
        response = client.get(f'/api/msx/milestones-for-customer/{sample_customer.id}')
        data = response.get_json()
        
        assert data['success'] is True
        # No local record + team check failed = on_my_team should be False
        assert data['milestones'][0]['on_my_team'] is False

    def test_create_task_requires_json(self, client, app):
        """Test POST /api/msx/tasks requires JSON body."""
        response = client.post('/api/msx/tasks', data='not json')
        assert response.status_code == 400
    
    def test_create_task_requires_fields(self, client, app):
        """Test POST /api/msx/tasks validates required fields."""
        response = client.post('/api/msx/tasks', 
            json={},
            content_type='application/json'
        )
        assert response.status_code == 400
        data = response.get_json()
        assert 'milestone_id' in data['error'] or 'required' in data['error']

    def test_create_account_task_is_saved_and_completed(self, client, sample_customer):
        """The shared endpoint saves account attribution without needing any milestone."""
        account_id = 'aabbccdd-1111-2222-3333-444455556666'
        customer = db.session.get(Customer, sample_customer.id)
        customer.tpid_url = f'https://example.test/?id={account_id}'
        db.session.commit()
        with (
            patch('app.routes.msx.create_task', return_value={
                'success': True, 'task_id': 'account-task', 'task_url': 'https://example.test/task',
            }) as create,
            patch('app.routes.msx.close_msx_task', return_value={'success': True}) as close,
        ):
            response = client.post('/api/msx/tasks', json={
                'customer_id': sample_customer.id, 'subject': 'Account workshop',
                'task_category': 861980004, 'complete_on_create': True,
            })
        assert response.status_code == 200
        assert response.json['completed'] is True
        assert create.call_args.kwargs['account_id'] == account_id
        assert create.call_args.kwargs['milestone_id'] is None
        close.assert_called_once_with('account-task')
        task = MsxTask.query.filter_by(msx_task_id='account-task').one()
        assert task.customer_id == sample_customer.id
        assert task.milestone_id is None
        assert task.msx_regarding_type == 'account'
        assert task.msx_regarding_id == account_id
        assert task.actual_end is not None
        assert task.statecode == 1

    def test_account_task_requires_a_linked_customer(self, client, sample_customer):
        """Unknown customers, missing links and ambiguous targets never call MSX."""
        db.session.get(Customer, sample_customer.id).tpid_url = None
        db.session.commit()
        with patch('app.routes.msx.create_task') as create:
            for target in (
                {'customer_id': sample_customer.id},
                {'customer_id': 999999},
                {'customer_id': sample_customer.id, 'milestone_id': 'milestone'},
            ):
                response = client.post('/api/msx/tasks', json={
                    **target, 'subject': 'Task', 'task_category': 861980004,
                })
                assert response.status_code in (400, 404)
                assert response.json['error']
        create.assert_not_called()
    
    @patch('app.routes.msx.close_msx_task')
    @patch('app.routes.msx.create_task')
    def test_create_task_success(
        self, mock_create_task, mock_close_task, client, app,
    ):
        """Test successful task creation."""
        mock_create_task.return_value = {
            'success': True,
            'task_id': 'new-task-123',
            'task_url': 'https://example.com/task/new-task-123'
        }
        mock_close_task.return_value = {'success': True}

        with app.app_context():
            db.session.add(Milestone(
                msx_milestone_id='milestone-abc',
                title='Completion Test Milestone',
                url='https://example.com/milestone-abc',
            ))
            db.session.commit()
        
        response = client.post('/api/msx/tasks',
            json={
                'milestone_id': 'milestone-abc',
                'subject': 'Test Task',
                'task_category': 861980004,
                'duration_minutes': 60,
                'description': 'Test description',
                'complete_on_create': True,
            },
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = response.get_json()
        assert data['success'] is True
        assert data['task_id'] == 'new-task-123'
        assert data['completed'] is True
        assert 'task_url' in data
        mock_close_task.assert_called_once_with('new-task-123')
        with app.app_context():
            task = MsxTask.query.filter_by(msx_task_id='new-task-123').one()
            assert task.statecode == 1
            assert task.statuscode == 5

    @patch('app.routes.msx.close_msx_task')
    @patch('app.routes.msx.create_task')
    def test_create_task_stays_open_without_completion_flag(
        self, mock_create_task, mock_close_task, client, app,
    ):
        """Shared task endpoint leaves non-note tasks open by default."""
        mock_create_task.return_value = {
            'success': True,
            'task_id': 'open-task-123',
            'task_url': 'https://example.com/task/open-task-123',
        }

        response = client.post('/api/msx/tasks', json={
            'milestone_id': 'milestone-abc',
            'subject': 'Open Task',
            'task_category': 861980004,
        })

        assert response.status_code == 200
        assert 'completed' not in response.get_json()
        mock_close_task.assert_not_called()

    def test_note_task_callers_request_completion(self):
        """Note form and Fill My Day complete created MSX activities."""
        note_form = Path('templates/note_form.html').read_text(encoding='utf-8')
        fill_my_day = Path('templates/fill_my_day.html').read_text(encoding='utf-8')

        msx_task_creator = note_form.split('function createTaskInMSX() {', 1)[1].split(
            '\nfunction ', 1,
        )[0]
        assert 'complete_on_create: true' in msx_task_creator
        assert fill_my_day.count('complete_on_create: true') == 1


class TestMilestoneStatusSorting:
    """Tests for milestone status sort order."""
    
    def test_status_sort_order_property(self, app, db_session, sample_user):
        """Test Milestone.status_sort_order property."""
        with app.app_context():
            from app.models import User
            user = User.query.first()
            
            milestone = Milestone(
                msx_milestone_id='sort-test',
                url='https://example.com/milestone',
                msx_status='On Track'
            )
            db.session.add(milestone)
            db.session.commit()
            
            # On Track should have low sort order (appears first)
            assert milestone.status_sort_order < 10
    
    def test_status_sort_order_unknown(self, app, db_session, sample_user):
        """Test sort order for unknown status."""
        with app.app_context():
            from app.models import User
            user = User.query.first()
            
            milestone = Milestone(
                msx_milestone_id='unknown-status',
                url='https://example.com/milestone',
                msx_status='Unknown Status'
            )
            db.session.add(milestone)
            db.session.commit()
            
            # Unknown status should sort last
            assert milestone.status_sort_order >= 99


class TestNoteMilestoneTaskFlow:
    """Tests for the full note -> milestone -> task flow."""
    
    def test_note_save_with_milestone_and_task_fields(self, client, app, db_session, sample_customer):
        """Test saving note with milestone and task creation fields."""
        msx_milestone_id = 'flow-test-milestone'
        
        # Authentication is isolated; failed task creation must still link the milestone.
        response = client.post(f'/note/new?customer_id={sample_customer.id}', data={
            'customer_id': sample_customer.id,
            'call_date': '2026-02-19',
            'content': '<p>Test call with milestone and task</p>',
            'milestone_msx_id': msx_milestone_id,
            'milestone_url': 'https://example.com/milestone',
            'milestone_name': 'Flow Test Milestone',
            'milestone_status': 'On Track',
            'milestone_status_code': '1',
            'task_subject': 'Flow Test Task',
            'task_category': '861980004',
            'task_duration': '60',
            'task_description': 'Test task description'
        }, follow_redirects=True)
        
        assert response.status_code == 200
        
        # Verify milestone was created and linked
        with app.app_context():
            milestone = Milestone.query.filter_by(msx_milestone_id=msx_milestone_id).first()
            assert milestone is not None
            assert milestone.msx_status == 'On Track'
            
            note = Note.query.filter_by(customer_id=sample_customer.id).first()
            assert note is not None
            assert milestone in note.milestones


# ---------------------------------------------------------------------------
# MSX writeback disable tests
# ---------------------------------------------------------------------------

class TestMsxWritebackDisabled:
    """Test that MSX_WRITEBACK_DISABLED blocks automatic write operations only.

    Manual actions (add_milestone_comment, create_task, team operations) should
    NOT be blocked - only the automatic upsert_milestone_comment is gated.
    """

    def test_upsert_comment_blocked(self, app):
        """upsert_milestone_comment should return error when writeback disabled."""
        from app.services.msx_api import upsert_milestone_comment
        with app.app_context():
            import os
            os.environ['MSX_WRITEBACK_DISABLED'] = 'true'
            try:
                result = upsert_milestone_comment('ms-id', 'text', 'ref')
                assert result['success'] is False
                assert 'disabled' in result['error'].lower()
            finally:
                os.environ.pop('MSX_WRITEBACK_DISABLED', None)

    def test_add_comment_not_blocked(self, app):
        """add_milestone_comment (manual) should NOT be blocked by writeback flag."""
        from app.services.msx_api import add_milestone_comment
        with app.app_context():
            import os
            os.environ['MSX_WRITEBACK_DISABLED'] = 'true'
            try:
                result = add_milestone_comment('ms-id', 'text')
                # Should attempt the MSX call, not return 'disabled'
                assert 'disabled' not in result.get('error', '').lower()
            finally:
                os.environ.pop('MSX_WRITEBACK_DISABLED', None)

    def test_create_task_not_blocked(self, app):
        """create_task (manual) should NOT be blocked by writeback flag."""
        from app.services.msx_api import create_task
        with app.app_context():
            import os
            os.environ['MSX_WRITEBACK_DISABLED'] = 'true'
            try:
                result = create_task('ms-id', 'subject', 1)
                # Should attempt the MSX call, not return 'disabled'
                assert 'disabled' not in result.get('error', '').lower()
            finally:
                os.environ.pop('MSX_WRITEBACK_DISABLED', None)

    def test_team_operations_not_blocked(self, app):
        """Team operations (manual) should NOT be blocked by writeback flag."""
        from app.services.msx_api import (
            add_user_to_milestone_team,
            remove_user_from_milestone_team,
            add_user_to_deal_team,
        )
        with app.app_context():
            import os
            os.environ['MSX_WRITEBACK_DISABLED'] = 'true'
            try:
                for fn in [add_user_to_milestone_team,
                           remove_user_from_milestone_team,
                           add_user_to_deal_team]:
                    result = fn('some-id')
                    # Should attempt the MSX call, not return 'disabled'
                    assert 'disabled' not in result.get('error', '').lower()
            finally:
                os.environ.pop('MSX_WRITEBACK_DISABLED', None)

    def test_writeback_allowed_when_not_set(self, app):
        """_is_writeback_disabled should return False when env var not set."""
        from app.services.msx_api import _is_writeback_disabled
        with app.app_context():
            import os
            os.environ.pop('MSX_WRITEBACK_DISABLED', None)
            assert _is_writeback_disabled() is False
