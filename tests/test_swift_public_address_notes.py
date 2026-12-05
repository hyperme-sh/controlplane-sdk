"""Schema-default public contract addresses carry a scanner note; other defaults do not."""
from pathlib import Path

from spanopticon_sdk_gen.swift_portability import install_swift_public_address_notes

ROOT = Path(__file__).resolve().parents[1]
MODELS = 'OpenAPIClient/Classes/OpenAPIs/Models'
ADDRESS = '    public private(set) var tokenContractAddress: String? = "0x036cbd53842c5426634e7929541ec2318f3dcf7e"'
OTHER = '    public private(set) var tokenType: String? = "Bearer"'


def test_note_is_added_once_to_address_defaults_only(tmp_path):
    model = tmp_path / MODELS / 'Status.swift'
    model.parent.mkdir(parents=True)
    model.write_text('\n'.join(['struct Status {', ADDRESS, OTHER, '}', '']))
    assert install_swift_public_address_notes(tmp_path) == [f'{MODELS}/Status.swift']
    first = model.read_text()
    lines = first.split('\n')
    assert lines[1].startswith(ADDRESS + '  // NOSONAR: ') and lines[2] == OTHER
    assert install_swift_public_address_notes(tmp_path) == []
    assert model.read_text() == first


def test_missing_models_directory_is_a_no_op(tmp_path):
    assert install_swift_public_address_notes(tmp_path) == []


def test_committed_swift_client_already_carries_the_note():
    text = (ROOT / 'sdk/rest/swift5' / MODELS / 'WalletPaymentWalletDepositStatus.swift').read_text()
    assert ADDRESS + '  // NOSONAR: ' in text
    assert install_swift_public_address_notes(ROOT / 'sdk/rest/swift5') == []
