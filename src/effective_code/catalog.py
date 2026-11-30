"""Offline built-in DSA problem catalog for instant visualization & offline fallback."""

from __future__ import annotations

from typing import Optional

from .leetcode_api import CodeSnippet, ProblemDetail


BUILTIN_PROBLEMS: dict[str, ProblemDetail] = {
    "two-sum": ProblemDetail(
        question_id="1",
        frontend_id="1",
        title="Two Sum",
        title_slug="two-sum",
        difficulty="Easy",
        topic_tags=["array", "hash-table"],
        example_testcases=["[2,7,11,15]\n9", "[3,2,4]\n6", "[3,3]\n6"],
        sample_testcase="[2,7,11,15]\n9",
        hints=[
            "A brute force approach checks every pair (O(n^2)).",
            "Can you store previously seen values in a hash map so lookup of (target - num) takes O(1)?",
        ],
        content_html=(
            "<p>Given an array of integers <code>nums</code> and an integer <code>target</code>, "
            "return indices of the two numbers such that they add up to <code>target</code>.</p>"
            "<p><strong>Example 1:</strong></p>"
            "<pre><strong>Input:</strong> nums = [2,7,11,15], target = 9\n"
            "<strong>Output:</strong> [0,1]\n"
            "<strong>Explanation:</strong> Because nums[0] + nums[1] == 9, we return [0, 1].</pre>"
            "<p><strong>Constraints:</strong></p>"
            "<ul><li>2 &lt;= nums.length &lt;= 10^4</li></ul>"
        ),
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:\n        \n",
            ),
            CodeSnippet(
                lang="C++",
                lang_slug="cpp",
                code="class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        \n    }\n};",
            ),
        ],
    ),
    "trapping-rain-water": ProblemDetail(
        question_id="42",
        frontend_id="42",
        title="Trapping Rain Water",
        title_slug="trapping-rain-water",
        difficulty="Hard",
        topic_tags=["array", "two-pointers", "dynamic-programming", "stack", "monotonic-stack"],
        example_testcases=["[0,1,0,2,1,0,1,3,2,1,2,1]", "[4,2,0,3,2,5]"],
        sample_testcase="[0,1,0,2,1,0,1,3,2,1,2,1]",
        hints=[
            "Water above bar i depends on min(max_left[i], max_right[i]) - height[i].",
            "Two pointers L and R can track left_max and right_max in O(1) space!",
        ],
        content_html=(
            "<p>Given <code>n</code> non-negative integers representing an elevation map where the width "
            "of each bar is <code>1</code>, compute how much water it can trap after raining.</p>"
            "<p><strong>Example 1:</strong></p>"
            "<pre><strong>Input:</strong> height = [0,1,0,2,1,0,1,3,2,1,2,1]\n"
            "<strong>Output:</strong> 6</pre>"
        ),
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def trap(self, height: List[int]) -> int:\n        \n",
            ),
        ],
    ),
    "container-with-most-water": ProblemDetail(
        question_id="11",
        frontend_id="11",
        title="Container With Most Water",
        title_slug="container-with-most-water",
        difficulty="Medium",
        topic_tags=["array", "two-pointers", "greedy"],
        example_testcases=["[1,8,6,2,5,4,8,3,7]", "[1,1]"],
        sample_testcase="[1,8,6,2,5,4,8,3,7]",
        hints=["Start with L=0 and R=n-1 and move the shorter wall inward."],
        content_html=(
            "<p>Find two lines that together with the x-axis form a container, "
            "such that the container contains the most water.</p>"
        ),
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def maxArea(self, height: List[int]) -> int:\n        \n",
            ),
        ],
    ),
    "invert-binary-tree": ProblemDetail(
        question_id="226",
        frontend_id="226",
        title="Invert Binary Tree",
        title_slug="invert-binary-tree",
        difficulty="Easy",
        topic_tags=["tree", "depth-first-search", "breadth-first-search", "binary-tree"],
        example_testcases=["[4,2,7,1,3,6,9]", "[2,1,3]"],
        sample_testcase="[4,2,7,1,3,6,9]",
        hints=["Visit each node and swap its left and right children."],
        content_html="<p>Given the <code>root</code> of a binary tree, invert the tree, and return its root.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def invertTree(self, root: Optional[TreeNode]) -> Optional[TreeNode]:\n        \n",
            ),
        ],
    ),
    "number-of-islands": ProblemDetail(
        question_id="200",
        frontend_id="200",
        title="Number of Islands",
        title_slug="number-of-islands",
        difficulty="Medium",
        topic_tags=["array", "depth-first-search", "breadth-first-search", "union-find", "matrix"],
        example_testcases=[
            '[["1","1","1","1","0"],["1","1","0","1","0"],["1","1","0","0","0"],["0","0","0","0","0"]]',
            '[["1","1","0","0","0"],["1","1","0","0","0"],["0","0","1","0","0"],["0","0","0","1","1"]]',
        ],
        sample_testcase='[["1","1","1","1","0"],["1","1","0","1","0"],["1","1","0","0","0"],["0","0","0","0","0"]]',
        hints=["Whenever you see unvisited land '1', run BFS/DFS to flood-fill the entire island."],
        content_html="<p>Given an m x n 2D binary grid representing '1's (land) and '0's (water), return the number of islands.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def numIslands(self, grid: List[List[str]]) -> int:\n        \n",
            ),
        ],
    ),
    "reverse-linked-list": ProblemDetail(
        question_id="206",
        frontend_id="206",
        title="Reverse Linked List",
        title_slug="reverse-linked-list",
        difficulty="Easy",
        topic_tags=["linked-list", "recursion"],
        example_testcases=["[1,2,3,4,5]", "[1,2]"],
        sample_testcase="[1,2,3,4,5]",
        hints=["Track prev, curr, and next_node while flipping curr.next = prev."],
        content_html="<p>Given the <code>head</code> of a singly linked list, reverse the list, and return the reversed list.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def reverseList(self, head: Optional[ListNode]) -> Optional[ListNode]:\n        \n",
            ),
        ],
    ),
    "coin-change": ProblemDetail(
        question_id="322",
        frontend_id="322",
        title="Coin Change",
        title_slug="coin-change",
        difficulty="Medium",
        topic_tags=["array", "dynamic-programming", "breadth-first-search"],
        example_testcases=["[1,2,5]\n11", "[2]\n3"],
        sample_testcase="[1,2,5]\n11",
        hints=["dp[a] = min(dp[a], 1 + dp[a - coin]) for each coin <= a."],
        content_html="<p>Return the fewest number of coins needed to make up amount.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def coinChange(self, coins: List[int], amount: int) -> int:\n        \n",
            ),
        ],
    ),
    "binary-search": ProblemDetail(
        question_id="704",
        frontend_id="704",
        title="Binary Search",
        title_slug="binary-search",
        difficulty="Easy",
        topic_tags=["array", "binary-search"],
        example_testcases=["[-1,0,3,5,9,12]\n9", "[-1,0,3,5,9,12]\n2"],
        sample_testcase="[-1,0,3,5,9,12]\n9",
        hints=["Halve the search interval [L, R] using mid = (L + R) // 2."],
        content_html="<p>Given a sorted array of integers <code>nums</code> and a <code>target</code>, return its index or -1.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def search(self, nums: List[int], target: int) -> int:\n        \n",
            ),
        ],
    ),
    "merge-intervals": ProblemDetail(
        question_id="56",
        frontend_id="56",
        title="Merge Intervals",
        title_slug="merge-intervals",
        difficulty="Medium",
        topic_tags=["array", "sorting"],
        example_testcases=["[[1,3],[2,6],[8,10],[15,18]]", "[[1,4],[4,5]]"],
        sample_testcase="[[1,3],[2,6],[8,10],[15,18]]",
        hints=["Sort intervals by start time, then merge overlapping intervals."],
        content_html="<p>Merge all overlapping intervals and return an array of the non-overlapping intervals.</p>",
        code_snippets=[
            CodeSnippet(
                lang="Python3",
                lang_slug="python3",
                code="class Solution:\n    def merge(self, intervals: List[List[int]]) -> List[List[int]]:\n        \n",
            ),
        ],
    ),
}

ID_TO_BUILTIN_SLUG = {p.frontend_id: p.title_slug for p in BUILTIN_PROBLEMS.values()}


def get_builtin_problem(identifier: str) -> Optional[ProblemDetail]:
    """Look up a built-in fallback problem by numeric ID or title slug."""
    ident = identifier.strip().lower().lstrip("#").strip("/")
    if ident.isdigit():
        slug = ID_TO_BUILTIN_SLUG.get(str(int(ident)))
        if slug:
            return BUILTIN_PROBLEMS.get(slug)
        return None
    return BUILTIN_PROBLEMS.get(ident)
