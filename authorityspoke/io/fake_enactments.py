"""Fake download client to get fake Enactments for testing."""

from __future__ import annotations

import datetime
import json
from typing import NoReturn

from legislice.download import (
    CitingProvisionLocation,
    Client,
    InboundReference,
    LegislicePathError,
    normalize_path,
)
from legislice.enactments import CrossReference, Enactment
from legislice.models import PublicationCoverage, RawEnactment

from authorityspoke.io import filepaths

# A dict indexing responses by iso-format date strings.
ResponsesByDate = dict[str, RawEnactment]
ResponsesByDateByPath = dict[str, dict[str, ResponsesByDate]]


class FakeClient(Client):
    """
    Repository for mocking API responses locally.

    Imitates the interface of :class:`legislice.download.Client`
    """

    def __init__(self, responses: ResponsesByDateByPath):
        """Populate fake client with fake response data."""
        self.responses = responses
        self.coverage: dict[str, PublicationCoverage] = {
            "/us/const": PublicationCoverage(
                uri="/us/const",
                latest_heading="United States Constitution",
                first_published=datetime.date(1788, 6, 21),
                earliest_in_db=datetime.date(1788, 6, 21),
                latest_in_db=datetime.date(1992, 5, 5),
            ),
            "/us/usc": PublicationCoverage(
                uri="/us/usc",
                latest_heading="United States Code (USC)",
                first_published=datetime.date(1926, 6, 30),
                earliest_in_db=datetime.date(2013, 7, 18),
                latest_in_db=datetime.date(2020, 8, 8),
            ),
            "/test/acts": PublicationCoverage(
                uri="/test/acts",
                latest_heading="Test Acts",
                first_published=datetime.date(1935, 4, 1),
                earliest_in_db=datetime.date(1935, 4, 1),
                latest_in_db=datetime.date(2013, 7, 18),
            ),
        }
        self.update_coverage_from_api = False

    @classmethod
    def from_file(cls, filename: str) -> FakeClient:
        """Create new FakeClient from JSON data."""
        responses_filepath = filepaths.get_directory_path("responses")
        response_path = responses_filepath / filename
        with open(response_path, "r") as f:
            responses = json.load(f)
        return cls(responses)

    def get_entry_closest_to_cited_path(self, path: str) -> ResponsesByDate | None:
        """Get key from responses attribute that gets the closest to the given path."""
        path = normalize_path(path)
        if self.responses.get(path):
            return self.responses[path]
        branches_that_start_path = [
            entry for entry in self.responses if path.startswith(entry)
        ]
        if not branches_that_start_path:
            return None
        name_of_best_entry = max(branches_that_start_path, key=len)
        return self.responses[name_of_best_entry]

    def search_tree_for_path(
        self, path: str, branch: RawEnactment
    ) -> RawEnactment | None:
        """Search responses attribute for keys that are partial paths to the given path."""
        path = normalize_path(path)
        if branch["node"] == path:
            return branch
        branches_that_start_path = [
            nested_node
            for nested_node in branch["children"]
            if path.startswith(nested_node["node"])
        ]
        if branches_that_start_path:
            return self.search_tree_for_path(
                path=path, branch=branches_that_start_path[0]
            )
        return None

    def fetch(
        self,
        query: str | CitingProvisionLocation | CrossReference | InboundReference,
        date: datetime.date | str = "",
    ) -> RawEnactment:
        """
        Fetch data about legislation at specified path and date from Client's assigned API root.

        :param path:
            A path to the desired legislation section using the United States Legislation Markup
            tree-like citation format. Examples: /us/const/amendment/IV, /us/usc/t17/s103

        :param date:
            A date when the desired version of the legislation was in effect. This does not need to
            be the "effective date" or the first date when the version was in effect. However, if
            you select a date when two versions of the provision were in effect at the same time,
            you will be given the version that became effective later.

        :returns:
            A fake JSON response in the format of the Legislice API.
        """
        if not isinstance(query, str):
            raise TypeError(f"Fake client expects a string query, not {type(query)}")
        responses = self.get_entry_closest_to_cited_path(query)
        if not responses:
            raise LegislicePathError(f"No enacted text found for query {query}")

        if isinstance(date, datetime.date):
            date = date.isoformat()

        if not date:
            selected_date = max(responses.keys())
        else:
            versions_not_later_than_query = [
                version_date for version_date in responses if version_date <= date
            ]
            if not versions_not_later_than_query:
                raise ValueError(
                    f"No enacted text found for query {query} after date {date}"
                )
            selected_date = max(versions_not_later_than_query)

        selected_version = responses[selected_date]
        if isinstance(query, CitingProvisionLocation):
            query = query.node
        if isinstance(query, (CrossReference, InboundReference)):
            query = query.target_uri
        responses_by_date = self.search_tree_for_path(
            path=query, branch=selected_version
        )
        if not responses_by_date:
            raise LegislicePathError(
                f"No enacted text found for query {query} after date {date}"
            )

        return responses_by_date

    def _fetch_from_url(self, url: str) -> NoReturn:
        raise RuntimeError("Network access not allowed from FakeClient")

    def read(
        self,
        query: str | CrossReference,
        date: datetime.date | str = "",
    ) -> Enactment:
        """Use text expansion, unlike a real client."""
        raw_enactment = self.fetch(query=query, date=date)
        enactment = self.read_from_json(raw_enactment)
        enactment.select_all()
        return enactment
