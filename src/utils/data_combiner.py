"""
Data Combiner Utility
Combines real and synthetic datasets for model training
"""

import pandas as pd
import numpy as np
from typing import Tuple, Optional
from pathlib import Path
from scipy.stats import ks_2samp


class DataCombiner:
    """Utility class for combining real and synthetic datasets"""

    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self.combination_stats = {}

    def combine_datasets(self,
                        real_data: pd.DataFrame,
                        synthetic_data: pd.DataFrame,
                        strategy: str = 'concatenate',
                        real_weight: float = 1.0,
                        synthetic_weight: float = 1.0,
                        real_ratio: float = None,
                        test_real_only: bool = True,
                        test_size: float = 0.2,
                        random_state: int = 42) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Combine real and synthetic datasets

        Args:
            real_data: Real transaction data
            synthetic_data: Synthetic transaction data
            strategy: 'concatenate', 'weighted', or 'stratified'
            real_weight: Weight for real data samples (for 'weighted' strategy)
            synthetic_weight: Weight for synthetic data samples
            real_ratio: Ratio of real data in final dataset (for 'stratified' strategy)
            test_real_only: If True, test set contains only real data
            test_size: Proportion of data for testing
            random_state: Random seed

        Returns:
            Tuple of (train_combined, test_real)
        """
        if self.verbose:
            print("\n" + "="*70)
            print("COMBINING REAL AND SYNTHETIC DATA")
            print("="*70)
            print(f"\nStrategy: {strategy}")
            print(f"Real data: {len(real_data):,} samples")
            print(f"Synthetic data: {len(synthetic_data):,} samples")

        # Add data source flags
        real_data = real_data.copy()
        synthetic_data = synthetic_data.copy()

        real_data['_data_source'] = 'real'
        synthetic_data['_data_source'] = 'synthetic'

        # Split real data into train/test first
        from sklearn.model_selection import train_test_split

        if test_real_only:
            # Test set = real data only
            real_train, real_test = train_test_split(
                real_data,
                test_size=test_size,
                random_state=random_state,
                stratify=real_data['is_fraud'] if 'is_fraud' in real_data.columns else None
            )

            if self.verbose:
                print(f"\n📊 Train/Test Split (Real Data):")
                print(f"   Real train: {len(real_train):,}")
                print(f"   Real test: {len(real_test):,}")
        else:
            # Test set = mix of real and synthetic
            combined_all = pd.concat([real_data, synthetic_data], ignore_index=True)
            combined_train, combined_test = train_test_split(
                combined_all,
                test_size=test_size,
                random_state=random_state,
                stratify=combined_all['is_fraud'] if 'is_fraud' in combined_all.columns else None
            )
            real_train = combined_train[combined_train['_data_source'] == 'real']
            real_test = combined_test

        # Combine training data based on strategy
        if strategy == 'concatenate':
            # Simple concatenation
            train_combined = pd.concat([real_train, synthetic_data], ignore_index=True)

        elif strategy == 'weighted':
            # Add sample weights
            real_train['_sample_weight'] = real_weight
            synthetic_data['_sample_weight'] = synthetic_weight
            train_combined = pd.concat([real_train, synthetic_data], ignore_index=True)

        elif strategy == 'stratified':
            # Mix in specific proportions
            if real_ratio is None:
                raise ValueError("real_ratio must be specified for stratified strategy")

            # Calculate how many synthetic samples to add
            n_real = len(real_train)
            n_synthetic_target = int(n_real * (1 - real_ratio) / real_ratio)

            # Sample synthetic data
            if n_synthetic_target < len(synthetic_data):
                synthetic_sample = synthetic_data.sample(
                    n=n_synthetic_target,
                    random_state=random_state
                )
            else:
                synthetic_sample = synthetic_data

            train_combined = pd.concat([real_train, synthetic_sample], ignore_index=True)

            if self.verbose:
                print(f"\n📊 Stratified Sampling:")
                print(f"   Target ratio (real:total): {real_ratio:.1%}")
                print(f"   Real samples: {len(real_train):,}")
                print(f"   Synthetic samples: {len(synthetic_sample):,}")
                print(f"   Actual ratio: {len(real_train)/len(train_combined):.1%}")
        else:
            raise ValueError(f"Unknown strategy: {strategy}")

        # Shuffle combined training data
        train_combined = train_combined.sample(frac=1, random_state=random_state).reset_index(drop=True)

        # Store statistics
        self._calculate_stats(real_train, synthetic_data, train_combined, real_test)

        if self.verbose:
            self._print_stats()

        return train_combined, real_test

    def _calculate_stats(self,
                        real_train: pd.DataFrame,
                        synthetic_data: pd.DataFrame,
                        train_combined: pd.DataFrame,
                        test_data: pd.DataFrame):
        """Calculate and store combination statistics"""

        self.combination_stats = {
            'real_train_count': len(real_train),
            'synthetic_count': len(synthetic_data),
            'combined_train_count': len(train_combined),
            'test_count': len(test_data),
            'real_ratio_in_train': len(real_train) / len(train_combined),
            'synthetic_ratio_in_train': len(synthetic_data) / len(train_combined),
        }

        # Fraud distribution
        if 'is_fraud' in train_combined.columns:
            self.combination_stats.update({
                'real_fraud_rate': real_train['is_fraud'].mean(),
                'synthetic_fraud_rate': synthetic_data['is_fraud'].mean(),
                'combined_fraud_rate': train_combined['is_fraud'].mean(),
                'test_fraud_rate': test_data['is_fraud'].mean(),
            })

    def _print_stats(self):
        """Print combination statistics"""
        print(f"\n{'='*70}")
        print("COMBINED DATASET STATISTICS")
        print(f"{'='*70}")

        print(f"\n📊 Dataset Composition:")
        print(f"   Real training samples: {self.combination_stats['real_train_count']:,}")
        print(f"   Synthetic samples: {self.combination_stats['synthetic_count']:,}")
        print(f"   Combined training samples: {self.combination_stats['combined_train_count']:,}")
        print(f"   Test samples (real only): {self.combination_stats['test_count']:,}")

        print(f"\n📈 Training Set Composition:")
        print(f"   Real data: {self.combination_stats['real_ratio_in_train']:.1%}")
        print(f"   Synthetic data: {self.combination_stats['synthetic_ratio_in_train']:.1%}")

        if 'combined_fraud_rate' in self.combination_stats:
            print(f"\n🚨 Fraud Distribution:")
            print(f"   Real train fraud rate: {self.combination_stats['real_fraud_rate']:.2%}")
            print(f"   Synthetic fraud rate: {self.combination_stats['synthetic_fraud_rate']:.2%}")
            print(f"   Combined train fraud rate: {self.combination_stats['combined_fraud_rate']:.2%}")
            print(f"   Test fraud rate: {self.combination_stats['test_fraud_rate']:.2%}")

    def check_distribution_similarity(self,
                                     real_data: pd.DataFrame,
                                     synthetic_data: pd.DataFrame,
                                     numeric_cols: list = None,
                                     significance_level: float = 0.05) -> dict:
        """
        Check if synthetic data has similar distribution to real data

        Args:
            real_data: Real data
            synthetic_data: Synthetic data
            numeric_cols: List of numeric columns to check
            significance_level: P-value threshold for similarity

        Returns:
            Dictionary with test results
        """
        if numeric_cols is None:
            numeric_cols = real_data.select_dtypes(include=[np.number]).columns.tolist()

        results = {}
        warnings = []

        print(f"\n{'='*70}")
        print("DISTRIBUTION SIMILARITY CHECK (Kolmogorov-Smirnov Test)")
        print(f"{'='*70}")
        print(f"\nSignificance level: {significance_level}")
        print(f"Testing {len(numeric_cols)} numeric columns...\n")

        for col in numeric_cols:
            if col in real_data.columns and col in synthetic_data.columns:
                # Remove NaN values
                real_vals = real_data[col].dropna()
                synth_vals = synthetic_data[col].dropna()

                if len(real_vals) > 0 and len(synth_vals) > 0:
                    # Perform KS test
                    statistic, pvalue = ks_2samp(real_vals, synth_vals)

                    is_similar = pvalue >= significance_level

                    results[col] = {
                        'statistic': statistic,
                        'pvalue': pvalue,
                        'is_similar': is_similar
                    }

                    status = "✅ SIMILAR" if is_similar else "⚠️  DIFFERENT"
                    print(f"{col:<30} {status:<15} (p={pvalue:.4f})")

                    if not is_similar:
                        warnings.append(f"{col} distribution differs significantly")

        if warnings:
            print(f"\n⚠️  WARNINGS:")
            for warning in warnings:
                print(f"   - {warning}")
            print(f"\n   Consider adjusting synthetic data generation for these columns")
        else:
            print(f"\n✅ All distributions are similar!")

        return results

    def get_sample_weights(self, combined_data: pd.DataFrame) -> np.ndarray:
        """
        Get sample weights for training

        Args:
            combined_data: Combined dataset with '_sample_weight' column

        Returns:
            Array of sample weights
        """
        if '_sample_weight' in combined_data.columns:
            return combined_data['_sample_weight'].values
        else:
            return np.ones(len(combined_data))


def simple_combine(real_path: str,
                  synthetic_path: str,
                  output_train_path: str,
                  output_test_path: str,
                  strategy: str = 'concatenate',
                  test_size: float = 0.2) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Simple function to combine datasets and save

    Args:
        real_path: Path to real data CSV
        synthetic_path: Path to synthetic data CSV
        output_train_path: Where to save combined training data
        output_test_path: Where to save test data
        strategy: Combination strategy
        test_size: Test set proportion

    Returns:
        Tuple of (train_combined, test_data)
    """
    print("\n📂 Loading datasets...")
    real_data = pd.read_csv(real_path)
    synthetic_data = pd.read_csv(synthetic_path)

    print(f"   Real: {len(real_data):,} rows")
    print(f"   Synthetic: {len(synthetic_data):,} rows")

    # Combine
    combiner = DataCombiner(verbose=True)
    train_combined, test_data = combiner.combine_datasets(
        real_data=real_data,
        synthetic_data=synthetic_data,
        strategy=strategy,
        test_size=test_size
    )

    # Save
    print(f"\n💾 Saving combined datasets...")
    train_combined.to_csv(output_train_path, index=False)
    test_data.to_csv(output_test_path, index=False)

    print(f"   ✅ Training data: {output_train_path}")
    print(f"   ✅ Test data: {output_test_path}")

    return train_combined, test_data


if __name__ == "__main__":
    print("\n" + "="*70)
    print("DATA COMBINER - EXAMPLE USAGE")
    print("="*70)

    # Example: Combine real and synthetic transaction data
    combiner = DataCombiner(verbose=True)

    # Load data
    real_data = pd.read_csv('../../data/raw/transactions.csv')

    # For this example, we'll create synthetic data by sampling
    # In practice, you'd load actual synthetic data
    print("\n⚠️  Note: Creating synthetic data from real data for demo purposes")
    print("   In practice, load actual synthetic data generated by your pipeline\n")

    synthetic_data = real_data.sample(frac=0.3, random_state=42)

    # Test different strategies
    print("\n" + "="*70)
    print("STRATEGY 1: Simple Concatenation")
    print("="*70)
    train1, test1 = combiner.combine_datasets(
        real_data=real_data,
        synthetic_data=synthetic_data,
        strategy='concatenate'
    )

    print("\n" + "="*70)
    print("STRATEGY 2: Stratified (70% real, 30% synthetic)")
    print("="*70)
    train2, test2 = combiner.combine_datasets(
        real_data=real_data,
        synthetic_data=synthetic_data,
        strategy='stratified',
        real_ratio=0.7
    )

    print("\n" + "="*70)
    print("STRATEGY 3: Weighted (2x weight for real data)")
    print("="*70)
    train3, test3 = combiner.combine_datasets(
        real_data=real_data,
        synthetic_data=synthetic_data,
        strategy='weighted',
        real_weight=2.0,
        synthetic_weight=1.0
    )

    print("\n✅ Data combiner demo complete!")
