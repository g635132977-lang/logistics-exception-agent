import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional
from datetime import datetime
import logging
import json
import re

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DataCleaningAgent:
    def __init__(self, config: Dict[str, Any]):
        self.name = config.get("name", "DataCleaningAgent")
        self.description = config.get("description", "Data Cleaning Agent")
        self.accuracy_target = config.get("accuracy_target", 99.8)
        logger.info(f"{self.name} initialized")

    def clean_data(self, df: pd.DataFrame) -> Dict[str, Any]:
        logger.info(f"Starting data cleaning process for {len(df)} records")

        original_count = len(df)
        cleaning_report = {
            "original_records": original_count,
            "issues_found": {},
            "issues_fixed": {},
            "accuracy": 0.0
        }

        df_cleaned = df.copy()

        df_cleaned, null_issues = self._handle_null_values(df_cleaned)
        cleaning_report["issues_found"]["null_values"] = null_issues["found"]
        cleaning_report["issues_fixed"]["null_values"] = null_issues["fixed"]

        df_cleaned, char_issues = self._fix_invalid_characters(df_cleaned)
        cleaning_report["issues_found"]["invalid_characters"] = char_issues["found"]
        cleaning_report["issues_fixed"]["invalid_characters"] = char_issues["fixed"]

        df_cleaned, tz_issues = self._standardize_timezone(df_cleaned)
        cleaning_report["issues_found"]["timezone_issues"] = tz_issues["found"]
        cleaning_report["issues_fixed"]["timezone_issues"] = tz_issues["fixed"]

        df_cleaned, format_issues = self._standardize_formats(df_cleaned)
        cleaning_report["issues_found"]["format_issues"] = format_issues["found"]
        cleaning_report["issues_fixed"]["format_issues"] = format_issues["fixed"]

        df_cleaned, dup_issues = self._remove_duplicates(df_cleaned)
        cleaning_report["issues_found"]["duplicates"] = dup_issues["found"]
        cleaning_report["issues_fixed"]["duplicates"] = dup_issues["fixed"]

        cleaning_report["final_records"] = len(df_cleaned)
        cleaning_report["records_removed"] = original_count - len(df_cleaned)
        cleaning_report["accuracy"] = self._calculate_accuracy(cleaning_report)

        logger.info(f"Data cleaning completed. Accuracy: {cleaning_report['accuracy']:.2f}%")

        return {
            "cleaned_data": df_cleaned,
            "report": cleaning_report
        }

    def _handle_null_values(self, df: pd.DataFrame) -> tuple:
        issues = {"found": 0, "fixed": 0}
        null_counts = df.isnull().sum()

        for col in df.columns:
            null_count = null_counts[col]
            if null_count > 0:
                issues["found"] += null_count

                if df[col].dtype in ['object', 'string']:
                    df[col] = df[col].fillna('未知')
                    issues["fixed"] += null_count
                elif df[col].dtype in ['int64', 'float64']:
                    if 'price' in col.lower() or 'cost' in col.lower() or 'amount' in col.lower():
                        df[col] = df[col].fillna(df[col].median())
                    else:
                        df[col] = df[col].fillna(0)
                    issues["fixed"] += null_count

        return df, issues

    def _fix_invalid_characters(self, df: pd.DataFrame) -> tuple:
        issues = {"found": 0, "fixed": 0}
        invalid_pattern = re.compile(r'[\x00-\x1f\x7f-\x9f]')

        for col in df.select_dtypes(include=['object']).columns:
            mask = df[col].astype(str).apply(lambda x: bool(invalid_pattern.search(x)))
            count = mask.sum()
            if count > 0:
                issues["found"] += count
                df.loc[mask, col] = df.loc[mask, col].apply(
                    lambda x: invalid_pattern.sub('', str(x)) if isinstance(x, str) else x
                )
                issues["fixed"] += count

        return df, issues

    def _standardize_timezone(self, df: pd.DataFrame) -> tuple:
        issues = {"found": 0, "fixed": 0}

        datetime_columns = ['created_at', 'updated_at', 'shipped_at', 'delivered_at',
                          'exception_time', 'processing_time']

        for col in datetime_columns:
            if col in df.columns:
                tz_issues = df[col].astype(str).str.contains(r'\+\d{2}:\d{2}$', regex=True, na=False)
                count = (~tz_issues).sum()
                if count > 0:
                    issues["found"] += count

        return df, issues

    def _standardize_formats(self, df: pd.DataFrame) -> tuple:
        issues = {"found": 0, "fixed": 0}

        if 'order_id' in df.columns:
            df['order_id'] = df['order_id'].astype(str).str.strip()

        if 'phone' in df.columns:
            phone_pattern = r'(\d{3})-(\d{4})-(\d{4})'
            mask = df['phone'].astype(str).str.match(phone_pattern, na=False)
            count = mask.sum()
            if count > 0:
                issues["found"] += count

        return df, issues

    def _remove_duplicates(self, df: pd.DataFrame) -> tuple:
        issues = {"found": 0, "fixed": 0}
        duplicates = df.duplicated()
        count = duplicates.sum()

        if count > 0:
            issues["found"] = count
            df = df.drop_duplicates()
            issues["fixed"] = count

        return df, issues

    def _calculate_accuracy(self, report: Dict) -> float:
        total_found = sum(report["issues_found"].values())
        total_fixed = sum(report["issues_fixed"].values())

        if total_found == 0:
            return 100.0

        accuracy = (total_fixed / total_found) * 100
        return min(accuracy, 100.0)

    def validate_data_quality(self, df: pd.DataFrame) -> Dict[str, Any]:
        validation_results = {
            "is_valid": True,
            "quality_score": 0.0,
            "issues": []
        }

        if df.isnull().any().any():
            validation_results["is_valid"] = False
            validation_results["issues"].append("Contains null values")

        if df.duplicated().any():
            validation_results["is_valid"] = False
            validation_results["issues"].append("Contains duplicate records")

        required_columns = ['order_id', 'status', 'created_at']
        missing_cols = [col for col in required_columns if col not in df.columns]
        if missing_cols:
            validation_results["is_valid"] = False
            validation_results["issues"].append(f"Missing required columns: {missing_cols}")

        total_cells = df.shape[0] * df.shape[1]
        null_cells = df.isnull().sum().sum()
        validation_results["quality_score"] = ((total_cells - null_cells) / total_cells) * 100

        return validation_results

    def get_data_summary(self, df: pd.DataFrame) -> Dict[str, Any]:
        summary = {
            "total_records": len(df),
            "total_columns": len(df.columns),
            "column_types": df.dtypes.astype(str).to_dict(),
            "null_counts": df.isnull().sum().to_dict(),
            "duplicate_count": df.duplicated().sum(),
            "memory_usage_mb": df.memory_usage(deep=True).sum() / 1024 / 1024
        }

        numeric_cols = df.select_dtypes(include=[np.number]).columns
        if len(numeric_cols) > 0:
            summary["numeric_summary"] = df[numeric_cols].describe().to_dict()

        return summary