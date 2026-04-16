import pandas as pd
import numpy as np
import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import (classification_report, confusion_matrix, roc_auc_score, 
                            precision_recall_curve, average_precision_score, roc_curve)
from imblearn.over_sampling import SMOTE
from imblearn.under_sampling import RandomUnderSampler
from imblearn.pipeline import Pipeline as ImbPipeline
import matplotlib.pyplot as plt
import seaborn as sns
import joblib
import json
from datetime import datetime
from typing import Dict, List, Tuple, Optional
import warnings
warnings.filterwarnings('ignore')

class LightGBMFraudClassifier:
    """
    LightGBM-based fraud classifier for high-confidence fraud detection.
    This serves as the second layer after Isolation Forest screening.
    """
    
    def __init__(self, 
                 learning_rate: float = 0.05,
                 n_estimators: int = 300,
                 max_depth: int = 7,
                 num_leaves: int = 31,
                 min_child_samples: int = 20,
                 subsample: float = 0.8,
                 colsample_bytree: float = 0.8,
                 random_state: int = 42):
        """
        Initialize LightGBM classifier
        
        Args:
            learning_rate: Learning rate for boosting
            n_estimators: Number of boosting iterations
            max_depth: Maximum tree depth
            num_leaves: Maximum number of leaves per tree
            min_child_samples: Minimum samples required in a leaf
            subsample: Subsample ratio of training data
            colsample_bytree: Subsample ratio of features
            random_state: Random seed
        """
        self.learning_rate = learning_rate
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.num_leaves = num_leaves
        self.min_child_samples = min_child_samples
        self.subsample = subsample
        self.colsample_bytree = colsample_bytree
        self.random_state = random_state
        
        # Initialize model
        self.model = lgb.LGBMClassifier(
            learning_rate=learning_rate,
            n_estimators=n_estimators,
            max_depth=max_depth,
            num_leaves=num_leaves,
            min_child_samples=min_child_samples,
            subsample=subsample,
            colsample_bytree=colsample_bytree,
            random_state=random_state,
            objective='binary',
            metric='auc',
            n_jobs=-1,
            verbose=-1
        )
        
        # Store metadata
        self.feature_names = None
        self.feature_importance = None
        self.training_date = None
        self.training_stats = {}
        self.label_encoder = None
        
    def fit(self, X: pd.DataFrame, y: np.ndarray, 
            feature_names: List[str] = None,
            handle_imbalance: bool = True,
            validation_split: float = 0.2,
            sample_weight: Optional[np.ndarray] = None):
        """
        Train the LightGBM classifier
        
        Args:
            X: Feature matrix
            y: Target labels (0 for legitimate, 1 for fraud)
            feature_names: List of feature names to use
            handle_imbalance: Whether to handle class imbalance
            validation_split: Fraction of data for validation
            sample_weight: Optional sample weights overrides
        """
        print("="*70)
        print("TRAINING LIGHTGBM FRAUD CLASSIFIER")
        print("="*70)
        
        # Store feature names
        if feature_names is None:
            self.feature_names = X.columns.tolist()
        else:
            self.feature_names = feature_names
        
        print(f"\n📊 Training data shape: {X.shape}")
        print(f"   - Samples: {X.shape[0]:,}")
        print(f"   - Features: {X.shape[1]}")
        print(f"   - Fraud rate: {y.mean():.2%}")
        
        # Select features
        X_selected = X[self.feature_names].copy()
        X_selected = X_selected.fillna(0)
        
        # Store training stats
        fraud_count = y.sum()
        legit_count = len(y) - fraud_count
        
        self.training_stats = {
            'n_samples': len(X_selected),
            'n_features': len(self.feature_names),
            'fraud_count': int(fraud_count),
            'legitimate_count': int(legit_count),
            'fraud_rate': float(y.mean()),
            'class_ratio': float(legit_count / fraud_count) if fraud_count > 0 else 0
        }
        
        print(f"\n📈 Class distribution:")
        print(f"   - Legitimate: {legit_count:,} ({(1-y.mean())*100:.1f}%)")
        print(f"   - Fraud: {fraud_count:,} ({y.mean()*100:.1f}%)")
        print(f"   - Imbalance ratio: {self.training_stats['class_ratio']:.1f}:1")
        
        # Split into train and validation
        if sample_weight is not None:
            X_train, X_val, y_train, y_val, sw_train, sw_val = train_test_split(
                X_selected, y, sample_weight, test_size=validation_split, 
                random_state=self.random_state, stratify=y
            )
        else:
            X_train, X_val, y_train, y_val = train_test_split(
                X_selected, y, test_size=validation_split, 
                random_state=self.random_state, stratify=y
            )
            sw_train, sw_val = None, None
        
        print(f"\n✂️  Data split:")
        print(f"   - Training: {len(X_train):,} samples")
        print(f"   - Validation: {len(X_val):,} samples")
        
        # Handle class imbalance
        if handle_imbalance and self.training_stats['class_ratio'] > 5:
            print(f"\n⚖️  Handling class imbalance...")
            X_train_resampled, y_train_resampled = self._handle_imbalance(X_train, y_train)
            
            print(f"   - Original training size: {len(X_train):,}")
            print(f"   - Resampled training size: {len(X_train_resampled):,}")
            print(f"   - New fraud rate: {y_train_resampled.mean():.2%}")
        else:
            X_train_resampled = X_train
            y_train_resampled = y_train
        
        # Train model
        print(f"\n🚀 Training LightGBM...")
        print(f"   - Learning rate: {self.learning_rate}")
        print(f"   - Number of estimators: {self.n_estimators}")
        print(f"   - Max depth: {self.max_depth}")
        
        # Only use sample_weight if resampling was not performed
        use_sw = sw_train if sample_weight is not None and len(X_train_resampled) == len(X_train) else None
        
        self.model.fit(
            X_train_resampled, 
            y_train_resampled,
            sample_weight=use_sw,
            eval_set=[(X_val, y_val)],
            eval_metric='auc',
            callbacks=[
                lgb.early_stopping(stopping_rounds=50, verbose=False),
                lgb.log_evaluation(period=0)  # Suppress per-iteration output
            ]
        )
        
        # Store feature importance
        self.feature_importance = pd.DataFrame({
            'feature': self.feature_names,
            'importance': self.model.feature_importances_
        }).sort_values('importance', ascending=False)
        
        # Store training date
        self.training_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        print("\n✅ Training complete!")
        print(f"   - Training date: {self.training_date}")
        print(f"   - Best iteration: {self.model.best_iteration_}")
        
        # Show top features
        print(f"\n🔝 Top 10 most important features:")
        for idx, row in self.feature_importance.head(10).iterrows():
            print(f"   {row['feature']:.<40} {row['importance']:.0f}")
        
        return self
    
    def _handle_imbalance(self, X: pd.DataFrame, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        Handle class imbalance using SMOTE and undersampling
        
        Args:
            X: Feature matrix
            y: Target labels
            
        Returns:
            Resampled X and y
        """
        # Define resampling strategy
        # First oversample minority class, then undersample majority class
        over = SMOTE(sampling_strategy=0.5, random_state=self.random_state)  # Oversample to 50% of majority
        under = RandomUnderSampler(sampling_strategy=0.8, random_state=self.random_state)  # Then undersample to 80%
        
        # Create pipeline
        pipeline = ImbPipeline(steps=[('o', over), ('u', under)])
        
        # Resample
        X_resampled, y_resampled = pipeline.fit_resample(X, y)
        
        return X_resampled, y_resampled
    
    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """
        Predict fraud (binary classification)
        
        Args:
            X: Feature matrix
            
        Returns:
            Binary predictions (0 for legitimate, 1 for fraud)
        """
        X_selected = X[self.feature_names].copy()
        X_selected = X_selected.fillna(0)
        
        predictions = self.model.predict(X_selected)
        return predictions
    
    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """
        Predict fraud probability
        
        Args:
            X: Feature matrix
            
        Returns:
            Fraud probabilities (0-1)
        """
        X_selected = X[self.feature_names].copy()
        X_selected = X_selected.fillna(0)
        
        probabilities = self.model.predict_proba(X_selected)
        return probabilities[:, 1]  # Return probability of fraud class
    
    def evaluate(self, X: pd.DataFrame, y_true: np.ndarray, threshold: float = 0.5) -> Dict:
        """
        Evaluate model performance
        
        Args:
            X: Feature matrix
            y_true: True labels
            threshold: Probability threshold for classification
            
        Returns:
            Dictionary with evaluation metrics
        """
        print("\n" + "="*70)
        print("EVALUATING MODEL PERFORMANCE")
        print("="*70)
        
        # Get predictions
        fraud_probs = self.predict_proba(X)
        predictions = (fraud_probs >= threshold).astype(int)
        
        # Calculate metrics
        from sklearn.metrics import (accuracy_score, precision_score, recall_score, 
                                     f1_score, roc_auc_score, average_precision_score)
        
        metrics = {
            'threshold': threshold,
            'accuracy': accuracy_score(y_true, predictions),
            'precision': precision_score(y_true, predictions, zero_division=0),
            'recall': recall_score(y_true, predictions),
            'f1_score': f1_score(y_true, predictions, zero_division=0),
            'roc_auc': roc_auc_score(y_true, fraud_probs),
            'pr_auc': average_precision_score(y_true, fraud_probs)
        }
        
        print(f"\n📊 Performance Metrics (Threshold: {threshold})")
        print(f"   - Accuracy:  {metrics['accuracy']:.4f}")
        print(f"   - Precision: {metrics['precision']:.4f}")
        print(f"   - Recall:    {metrics['recall']:.4f}")
        print(f"   - F1 Score:  {metrics['f1_score']:.4f}")
        print(f"   - ROC AUC:   {metrics['roc_auc']:.4f}")
        print(f"   - PR AUC:    {metrics['pr_auc']:.4f}")
        
        # Confusion matrix
        cm = confusion_matrix(y_true, predictions)
        print(f"\n📋 Confusion Matrix:")
        print(f"   True Negatives:  {cm[0, 0]:,}")
        print(f"   False Positives: {cm[0, 1]:,}")
        print(f"   False Negatives: {cm[1, 0]:,}")
        print(f"   True Positives:  {cm[1, 1]:,}")
        
        # Business metrics
        total_fraud = y_true.sum()
        detected_fraud = cm[1, 1]
        false_alarms = cm[0, 1]
        
        print(f"\n💼 Business Metrics:")
        print(f"   - Total Fraud Cases: {total_fraud:,}")
        print(f"   - Detected Fraud: {detected_fraud:,} ({detected_fraud/total_fraud*100:.1f}%)")
        print(f"   - Missed Fraud: {total_fraud - detected_fraud:,}")
        print(f"   - False Alarms: {false_alarms:,} ({false_alarms/len(y_true)*100:.2f}%)")
        
        metrics['confusion_matrix'] = cm.tolist()
        metrics['total_fraud'] = int(total_fraud)
        metrics['detected_fraud'] = int(detected_fraud)
        metrics['false_alarms'] = int(false_alarms)
        
        return metrics
    
    def plot_performance(self, X: pd.DataFrame, y_true: np.ndarray, save_path: str = None):
        """
        Create comprehensive performance visualizations
        
        Args:
            X: Feature matrix
            y_true: True labels
            save_path: Path to save the plot
        """
        fraud_probs = self.predict_proba(X)
        
        fig = plt.figure(figsize=(16, 12))
        gs = fig.add_gridspec(3, 3, hspace=0.3, wspace=0.3)
        
        # 1. Probability Distribution
        ax1 = fig.add_subplot(gs[0, 0])
        ax1.hist(fraud_probs[y_true == 0], bins=50, alpha=0.6, label='Legitimate', color='green', density=True)
        ax1.hist(fraud_probs[y_true == 1], bins=50, alpha=0.6, label='Fraud', color='red', density=True)
        ax1.axvline(0.5, color='black', linestyle='--', label='Default Threshold')
        ax1.set_xlabel('Fraud Probability')
        ax1.set_ylabel('Density')
        ax1.set_title('Fraud Probability Distribution')
        ax1.legend()
        ax1.grid(True, alpha=0.3)
        
        # 2. ROC Curve
        ax2 = fig.add_subplot(gs[0, 1])
        fpr, tpr, _ = roc_curve(y_true, fraud_probs)
        roc_auc = roc_auc_score(y_true, fraud_probs)
        ax2.plot(fpr, tpr, color='darkorange', lw=2, label=f'ROC (AUC = {roc_auc:.3f})')
        ax2.plot([0, 1], [0, 1], color='navy', lw=2, linestyle='--', label='Random')
        ax2.set_xlabel('False Positive Rate')
        ax2.set_ylabel('True Positive Rate')
        ax2.set_title('ROC Curve')
        ax2.legend()
        ax2.grid(True, alpha=0.3)
        
        # 3. Precision-Recall Curve
        ax3 = fig.add_subplot(gs[0, 2])
        precision, recall, _ = precision_recall_curve(y_true, fraud_probs)
        pr_auc = average_precision_score(y_true, fraud_probs)
        ax3.plot(recall, precision, color='blue', lw=2, label=f'PR (AUC = {pr_auc:.3f})')
        ax3.set_xlabel('Recall')
        ax3.set_ylabel('Precision')
        ax3.set_title('Precision-Recall Curve')
        ax3.legend()
        ax3.grid(True, alpha=0.3)
        
        # 4. Confusion Matrix
        ax4 = fig.add_subplot(gs[1, 0])
        predictions = (fraud_probs >= 0.5).astype(int)
        cm = confusion_matrix(y_true, predictions)
        sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=ax4, cbar=False)
        ax4.set_xlabel('Predicted')
        ax4.set_ylabel('Actual')
        ax4.set_title('Confusion Matrix')
        ax4.set_xticklabels(['Legitimate', 'Fraud'])
        ax4.set_yticklabels(['Legitimate', 'Fraud'])
        
        # 5. Feature Importance (Top 15)
        ax5 = fig.add_subplot(gs[1, 1:])
        top_features = self.feature_importance.head(15)
        ax5.barh(range(len(top_features)), top_features['importance'].values, color='steelblue')
        ax5.set_yticks(range(len(top_features)))
        ax5.set_yticklabels(top_features['feature'].values)
        ax5.set_xlabel('Importance')
        ax5.set_title('Top 15 Most Important Features')
        ax5.grid(True, alpha=0.3, axis='x')
        ax5.invert_yaxis()
        
        # 6. Threshold Analysis
        ax6 = fig.add_subplot(gs[2, :])
        thresholds = np.linspace(0, 1, 100)
        precisions = []
        recalls = []
        f1_scores = []
        
        for thresh in thresholds:
            preds = (fraud_probs >= thresh).astype(int)
            from sklearn.metrics import precision_score, recall_score, f1_score
            precisions.append(precision_score(y_true, preds, zero_division=0))
            recalls.append(recall_score(y_true, preds, zero_division=0))
            f1_scores.append(f1_score(y_true, preds, zero_division=0))
        
        ax6.plot(thresholds, precisions, label='Precision', linewidth=2)
        ax6.plot(thresholds, recalls, label='Recall', linewidth=2)
        ax6.plot(thresholds, f1_scores, label='F1 Score', linewidth=2)
        ax6.axvline(0.5, color='black', linestyle='--', alpha=0.5, label='Default Threshold')
        ax6.set_xlabel('Threshold')
        ax6.set_ylabel('Score')
        ax6.set_title('Metrics vs Threshold')
        ax6.legend()
        ax6.grid(True, alpha=0.3)
        
        plt.suptitle('LightGBM Fraud Classifier - Performance Analysis', fontsize=16, fontweight='bold')
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
            print(f"\n📊 Performance plots saved to: {save_path}")
        
        plt.show()
    
    def find_optimal_threshold(self, X: pd.DataFrame, y_true: np.ndarray, 
                               metric: str = 'f1') -> float:
        """
        Find optimal threshold for classification
        
        Args:
            X: Feature matrix
            y_true: True labels
            metric: Metric to optimize
            
        Returns:
            Optimal threshold
        """
        fraud_probs = self.predict_proba(X)
        
        thresholds = np.linspace(0.1, 0.9, 80)
        best_threshold = 0.5
        best_score = 0
        
        from sklearn.metrics import f1_score, precision_score, recall_score
        
        for threshold in thresholds:
            predictions = (fraud_probs >= threshold).astype(int)
            
            if metric == 'f1':
                score = f1_score(y_true, predictions, zero_division=0)
            elif metric == 'precision':
                score = precision_score(y_true, predictions, zero_division=0)
            elif metric == 'recall':
                score = recall_score(y_true, predictions, zero_division=0)
            
            if score > best_score:
                best_score = score
                best_threshold = threshold
        
        print(f"\n🎯 Optimal threshold for {metric}: {best_threshold:.4f}")
        print(f"   - {metric.capitalize()}: {best_score:.4f}")
        
        return best_threshold
    
    def save(self, filepath: str):
        """Save model to disk"""
        model_data = {
            'model': self.model,
            'feature_names': self.feature_names,
            'feature_importance': self.feature_importance,
            'training_date': self.training_date,
            'training_stats': self.training_stats,
            'hyperparameters': {
                'learning_rate': self.learning_rate,
                'n_estimators': self.n_estimators,
                'max_depth': self.max_depth,
                'num_leaves': self.num_leaves,
                'min_child_samples': self.min_child_samples,
                'subsample': self.subsample,
                'colsample_bytree': self.colsample_bytree,
                'random_state': self.random_state
            }
        }
        
        joblib.dump(model_data, filepath)
        print(f"\n💾 Model saved to: {filepath}")
    
    @classmethod
    def load(cls, filepath: str):
        """Load model from disk"""
        model_data = joblib.load(filepath)
        
        # Create new instance
        classifier = cls(
            learning_rate=model_data['hyperparameters']['learning_rate'],
            n_estimators=model_data['hyperparameters']['n_estimators'],
            max_depth=model_data['hyperparameters']['max_depth'],
            num_leaves=model_data['hyperparameters']['num_leaves'],
            min_child_samples=model_data['hyperparameters']['min_child_samples'],
            subsample=model_data['hyperparameters']['subsample'],
            colsample_bytree=model_data['hyperparameters']['colsample_bytree'],
            random_state=model_data['hyperparameters']['random_state']
        )
        
        # Restore saved components
        classifier.model = model_data['model']
        classifier.feature_names = model_data['feature_names']
        classifier.feature_importance = model_data['feature_importance']
        classifier.training_date = model_data['training_date']
        classifier.training_stats = model_data['training_stats']
        
        print(f"✅ Model loaded from: {filepath}")
        print(f"   - Training date: {classifier.training_date}")
        print(f"   - Features: {len(classifier.feature_names)}")
        
        return classifier


if __name__ == "__main__":
    print("\n" + "="*70)
    print("LIGHTGBM FRAUD CLASSIFIER MODULE")
    print("="*70)
    print("\nThis module is ready to use!")
    print("Run the training script to train the model.")