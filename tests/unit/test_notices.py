"""What a paper prints about itself can only take rights away. The wordings are from real papers."""

from __future__ import annotations

import pytest

from preflight.data.notices import find_notice, without_contacts, without_paperwork

AIAA = (
    "Copyright \u00a9 2000 by the American Institute of Aeronautics and Astronautics, Inc. No "
    "copyright is asserted in the United States under Title 17, U.S. Code. All other rights are "
    "reserved by the copyright owner."
)


@pytest.mark.parametrize(
    "text",
    [
        "Copyright 2004 by the authors",
        "\u00a9 2004 Boeing",
        "Copyright@ by Boeing",
        "Copyright by authors. Published by the American Institute of Aeronautics with permission",
        "For permission to copy or to republish, contact the copyright owner named",
        "contact the copyright awncr named 011 the first pagc",
        "For AIAA.held copyright, write to AIAA Permissions Department",
        "Cop?right @ 20t)1 by the American Institute",
        "Copyright 02003 by the American Institute",
        "02002, ATK Thiokol Propulsion",
        "paid directly to the Copyright Clearance Center",
        "Published with permission. All Rights Reserved.",
        AIAA,
    ],
)
def test_a_publishers_notice_blocks_full_text(text: str) -> None:
    assert find_notice(["First page", "", "", "", text]) == "copyright_notice"


@pytest.mark.parametrize(
    "text",
    [
        "Copyright 2001. This is a work of the U.S. Government and is not subject to copyright.",
        "This material is declared a work of the U.S. Government.",
        "a garbled \u00a9 sign",
        "In 2004 the rights of way were reserved for tests.",
        "DISTRIBUTION STATEMENT A. Approved for public release; distribution is unlimited.",
        "Distribution authorized to the public; December 2012.",
    ],
)
def test_other_papers_pass(text: str) -> None:
    assert find_notice(["First page", text]) is None


def test_one_papers_statement_does_not_cover_the_next_paper_in_a_volume() -> None:
    government = "Copyright 2001. This is a work of the U.S. Government."
    company = "Copyright 2001 by Boeing."
    assert find_notice([government, "text " * 100, company]) == "copyright_notice"


@pytest.mark.parametrize(
    "text",
    [
        "SBIR Rights Notice These data are furnished with SBIR rights",
        "contains technical data subject to the ITAR",
        "Export controlled information",
        "This draft is not for public release",
        "Statement C: Distribution authorized to U.S. Government agencies and their contractors",
        "DISTRIBUTION STATEMENT D. Distribution limited",
        "it will notbe citedor reproducedwithoutthe permissionof the author",
    ],
)
def test_a_release_limit_blocks_full_text(text: str) -> None:
    assert find_notice([text]) == "release_limit"


def test_forms_are_blanked_and_later_pages_keep_their_number() -> None:
    pages = ["Title", "REPORT  DOCUMENTATION\nPAGE Form Approved", "Text"]
    assert without_paperwork(pages) == ["Title", "", "Text"]


def test_contact_details_are_masked_and_numbers_are_not() -> None:
    text = "Ask Jo (jo.doe@msfc.nasa.gov, 256-555-0100 or (256) 555-0101) about 100.200 kPa."
    assert without_contacts(text) == "Ask Jo ([email], [phone] or [phone]) about 100.200 kPa."
